"""Approval manager: enforces explicit customer consent and combined validation before committing state."""
from __future__ import annotations

import copy
import json
from typing import Any

from audit.trace_manager import TraceManager
from database.repository import TripRepository
from services.budget_service import calculate_budget
from services.data_service import DataService
from services.validation_service import validate_itinerary


def approve_initial_trip(
    trip_id: str,
    repo: TripRepository,
    customer_note: str = "Customer approved proposed itinerary",
) -> dict[str, Any]:
    """Commit initial proposed trip as an explicitly approved version (creates approved v2 or approves v1)."""
    trip = repo.get_trip(trip_id)
    ver = repo.get_trip_version(trip_id)
    if not trip or not ver:
        raise ValueError(f"Trip {trip_id} not found.")
    if not ver["validation"].get("valid", False):
        return {
            "committed": False,
            "reason": "Cannot approve an itinerary with unresolved validation errors.",
            "errors": ver["validation"].get("errors", []),
        }

    approved_bookings = copy.deepcopy(ver["bookings"])
    for b in approved_bookings:
        b["status"] = "approved"

    budget = calculate_budget(approved_bookings, float(trip["budget_inr"]), int(trip["travellers"]))
    next_v = repo.get_next_version_number(trip_id)
    repo.save_version(
        trip_id=trip_id,
        version_number=next_v,
        status="approved",
        itinerary=ver["itinerary"],
        budget=budget,
        validation=ver["validation"],
        bookings=approved_bookings,
        notes=customer_note,
        make_current=True,
    )
    repo.record_approval(trip_id=trip_id, item_id=f"VERSION_{next_v}", decision="accepted", customer_note=customer_note)
    return {"committed": True, "version_number": next_v, "status": "approved"}


def apply_customer_decisions(
    trip_id: str,
    change_id: str,
    selected_option: dict[str, Any],
    item_decisions: dict[str, str],
    repo: TripRepository,
    data_service: DataService | None = None,
    customer_note: str = "",
) -> dict[str, Any]:
    """Apply accepted changes, ignore rejected ones, revalidate combined plan, and commit only if valid."""
    ds = data_service or DataService()
    tracer = TraceManager(repo)
    run_id = tracer.new_run_id("APPR")

    trip = repo.get_trip(trip_id)
    cur_ver = repo.get_trip_version(trip_id)
    if not trip or not cur_ver:
        raise ValueError(f"Trip {trip_id} not found.")

    changes = selected_option.get("changes", [])
    accepted = [c for c in changes if item_decisions.get(c["change_item_id"]) == "accept"]
    rejected = [c for c in changes if item_decisions.get(c["change_item_id"]) != "accept"]

    with tracer.trace_step(run_id, "approval", "record_customer_decisions", trip_id=trip_id):
        for c in changes:
            dec = "accepted" if item_decisions.get(c["change_item_id"]) == "accept" else "rejected"
            repo.record_approval(
                trip_id=trip_id,
                change_id=change_id,
                item_id=c["change_item_id"],
                decision=dec,
                customer_note=customer_note,
            )

    # Case 1: Customer rejected ALL changes (TC06)
    if not accepted:
        repo.finalize_change_proposal(
            change_id=change_id,
            version_after=None,
            customer_decisions=item_decisions,
            status="rejected_all",
        )
        return {
            "committed": False,
            "rejected_all": True,
            "version_number": cur_ver["version_number"],
            "message": "All proposed changes were rejected. Approved itinerary remains unchanged.",
        }

    # Case 2: Apply ONLY accepted changes to a fresh copy of approved bookings
    candidate_bookings = copy.deepcopy(cur_ver["bookings"])
    for chg in accepted:
        new_b = copy.deepcopy(chg["new_booking"])
        new_b["status"] = "approved"
        replaced = False
        for idx, b in enumerate(candidate_bookings):
            if b["booking_id"] == chg["booking_id"]:
                candidate_bookings[idx] = new_b
                replaced = True
                break
        if not replaced:
            candidate_bookings.append(new_b)

    # Revalidate combined result (blocks invalid partial sets like TC04 broken combinations)
    prefs_map = {p["key"]: p["value"] for p in trip.get("preferences", [])}
    fixed_events_raw = []
    if "fixed_events" in prefs_map:
        try:
            fixed_events_raw = json.loads(prefs_map["fixed_events"])
        except Exception:
            fixed_events_raw = []

    trip_meta = {
        "travellers": int(trip["travellers"]),
        "budget_inr": float(trip["budget_inr"]),
        "mobility_need": prefs_map.get("mobility_need", "moderate"),
        "start_date": trip["start_date"],
        "fixed_events": fixed_events_raw,
    }
    with tracer.trace_step(run_id, "approval", "revalidate_combined_plan", trip_id=trip_id) as tctx:
        validation = validate_itinerary(candidate_bookings, trip_meta, ds)
        budget = calculate_budget(candidate_bookings, float(trip["budget_inr"]), int(trip["travellers"]))
        tctx["metadata"] = {"valid": validation["valid"], "errors": validation["errors"]}
        if not validation["valid"]:
            tctx["status"] = "blocked_invalid_combination"

    if not validation["valid"]:
        return {
            "committed": False,
            "rejected_all": False,
            "blocked_invalid": True,
            "validation": validation,
            "version_number": cur_ver["version_number"],
            "message": "Accepted combination leaves the itinerary invalid; changes were NOT committed.",
        }

    # Rebuild day-by-day view
    days_map: dict[str, list[dict[str, Any]]] = {}
    for b in candidate_bookings:
        if b.get("status") not in ("cancelled", "missed", "rejected"):
            days_map.setdefault(b["date"], []).append(b)
    days = [{"date": d, "items": sorted(days_map[d], key=lambda x: x["start_time"])} for d in sorted(days_map)]

    new_itinerary = {
        **cur_ver["itinerary"],
        "days": days,
        "last_change_summary": {
            "change_id": change_id,
            "accepted": [c["summary"] for c in accepted],
            "rejected": [c["summary"] for c in rejected],
        },
    }
    next_v = repo.get_next_version_number(trip_id)
    repo.save_version(
        trip_id=trip_id,
        version_number=next_v,
        status="approved",
        itinerary=new_itinerary,
        budget=budget,
        validation=validation,
        bookings=candidate_bookings,
        notes=f"Committed partial/full disruption update ({change_id}): {len(accepted)} accepted, {len(rejected)} rejected.",
        make_current=True,
    )
    repo.finalize_change_proposal(
        change_id=change_id,
        version_after=next_v,
        customer_decisions=item_decisions,
        status="partially_approved" if rejected else "approved",
    )

    return {
        "committed": True,
        "version_number": next_v,
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "budget": budget,
        "validation": validation,
    }
