"""Partial replanning orchestrator for disruptions (cancellations, missed departures, delays)."""
from __future__ import annotations

import copy
import uuid
from datetime import datetime, timedelta
from typing import Any

from agents.disruption_agent import interpret_disruption
from audit.trace_manager import TraceManager
from database.repository import TripRepository
from services.budget_service import calculate_budget
from services.data_service import DataService, city_codes, normalize_city
from services.dependency_service import find_dependents
from services.llm_provider import LLMProvider
from services.validation_service import validate_itinerary


def _hhmm(ts: str) -> str:
    return ts.split("T", 1)[1][:5] if "T" in ts else ts[:5]


def _hhmm_min(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _min_to_hhmm(mins: int) -> str:
    return f"{(mins // 60) % 24:02d}:{mins % 60:02d}"


def _build_option_for_transport(
    option_id: str,
    candidate_t: dict[str, Any],
    target_booking: dict[str, Any],
    current_bookings: list[dict[str, Any]],
    dependents: list[dict[str, Any]],
    trip: dict[str, Any],
    disruption_type: str,
    ds: DataService,
    force_hotel_switch: bool = False,
) -> dict[str, Any]:
    """Construct an option with atomic per-item change patches while preserving unaffected items."""
    travellers = int(trip["travellers"])
    changes: list[dict[str, Any]] = []
    simulated_bookings = copy.deepcopy(current_bookings)
    dep_ids = {d["booking_id"] for d in dependents}
    preserved_ids = [
        b["booking_id"]
        for b in current_bookings
        if b["booking_id"] != target_booking["booking_id"] and b["booking_id"] not in dep_ids
    ]

    # 1. Transport replacement change
    new_dep = candidate_t["departure"]
    new_arr = candidate_t["arrival"]
    arr_date = new_arr[:10]
    arr_min = _hhmm_min(_hhmm(new_arr))
    new_t_cost = float(candidate_t["price_inr"]) * travellers
    old_t_cost = float(target_booking["cost_inr"])

    new_transport_booking = copy.deepcopy(target_booking)
    new_transport_booking["title"] = (
        f"{candidate_t['operator']} {candidate_t['service_number']} ({candidate_t['origin']} -> {candidate_t['destination']})"
    )
    new_transport_booking["date"] = new_dep[:10]
    new_transport_booking["start_time"] = new_dep
    new_transport_booking["end_time"] = new_arr
    new_transport_booking["source_record_id"] = candidate_t["transport_id"]
    new_transport_booking["cost_inr"] = new_t_cost
    new_transport_booking["status"] = "proposed"
    new_transport_booking["details"] = {
        **target_booking.get("details", {}),
        "arrival_date": arr_date,
        "price_per_person_inr": candidate_t["price_inr"],
        "replaced_from": target_booking["source_record_id"],
        "disruption_type": disruption_type,
    }

    changes.append(
        {
            "change_item_id": f"{option_id}_CHG_TRANSPORT",
            "booking_id": target_booking["booking_id"],
            "booking_type": "transport",
            "action": "replace",
            "summary": (
                f"Replace {target_booking['source_record_id']} ({_hhmm(target_booking['start_time'])}->{_hhmm(target_booking['end_time'])}) "
                f"with {candidate_t['transport_id']} ({candidate_t['operator']} {candidate_t['service_number']}, "
                f"{_hhmm(new_dep)}->{_hhmm(new_arr)}, INR {new_t_cost:,.0f})"
            ),
            "cost_delta_inr": round(new_t_cost - old_t_cost, 2),
            "new_booking": new_transport_booking,
            "original_status_update": "missed" if disruption_type == "missed_departure" else "cancelled",
        }
    )

    for idx, b in enumerate(simulated_bookings):
        if b["booking_id"] == target_booking["booking_id"]:
            simulated_bookings[idx] = new_transport_booking

    # 2. Check dependent hotel first (if late arrival breaks no-show cutoff or force_hotel_switch)
    hotel_b = next((d for d in dependents if d["booking_type"] == "hotel"), None)
    active_hotel_rec = ds.find_hotel_by_id(hotel_b["source_record_id"]) if hotel_b else None
    hotel_changed_to: dict[str, Any] | None = None

    if hotel_b and active_hotel_rec:
        est_hotel_arr_min = arr_min + 45
        cutoff_min = _hhmm_min(active_hotel_rec["no_show_cutoff"])
        if est_hotel_arr_min > cutoff_min or force_hotel_switch:
            # Find alternative hotel in same city that accepts later arrival
            dest = normalize_city(trip["destination_city"])
            nights = int(hotel_b["details"].get("nights", 1))
            rooms_needed = int(hotel_b["details"].get("rooms_needed", 1))
            alt_hotels = [
                h for h in ds.get_hotels()
                if normalize_city(h["city"]) == dest
                and h["hotel_id"] != active_hotel_rec["hotel_id"]
                and int(h["rooms_available"]) >= rooms_needed
                and _hhmm_min(h["no_show_cutoff"]) >= est_hotel_arr_min
            ]
            alt_hotels.sort(key=lambda h: h["nightly_rate_inr"])
            if alt_hotels:
                h_new = alt_hotels[0]
                hotel_changed_to = h_new
                new_h_cost = float(h_new["nightly_rate_inr"]) * nights * rooms_needed
                new_h_b = copy.deepcopy(hotel_b)
                new_h_b["title"] = f"{h_new['name']} ({h_new['area']}, {nights} nights)"
                new_h_b["location"] = f"{h_new['area']}, {h_new['city']}"
                new_h_b["source_record_id"] = h_new["hotel_id"]
                new_h_b["cost_inr"] = new_h_cost
                new_h_b["status"] = "proposed"
                new_h_b["details"] = {
                    **hotel_b["details"],
                    "nightly_rate_inr": h_new["nightly_rate_inr"],
                    "no_show_cutoff": h_new["no_show_cutoff"],
                    "late_checkin_until": h_new["late_checkin_until"],
                }
                changes.append(
                    {
                        "change_item_id": f"{option_id}_CHG_HOTEL",
                        "booking_id": hotel_b["booking_id"],
                        "booking_type": "hotel",
                        "action": "replace",
                        "summary": (
                            f"Switch hotel from {active_hotel_rec['name']} (cutoff {active_hotel_rec['no_show_cutoff']}) "
                            f"to {h_new['name']} (cutoff {h_new['no_show_cutoff']}, INR {new_h_cost:,.0f})"
                        ),
                        "cost_delta_inr": round(new_h_cost - float(hotel_b["cost_inr"]), 2),
                        "new_booking": new_h_b,
                    }
                )
                for idx, b in enumerate(simulated_bookings):
                    if b["booking_id"] == hotel_b["booking_id"]:
                        simulated_bookings[idx] = new_h_b
                active_hotel_rec = h_new

    # 3. Check dependent arrival transfer
    trf_b = next((d for d in dependents if d["booking_type"] == "transfer"), None)
    effective_trf_end_min = arr_min + 45
    if trf_b:
        dest = normalize_city(trip["destination_city"])
        target_hotel_name = (hotel_changed_to["name"] if hotel_changed_to else active_hotel_rec["name"]) if active_hotel_rec else ""
        hub = "Railway Station" if candidate_t["mode"] == "train" else "Airport"
        matching_trfs = [
            tr for tr in ds.get_transfers()
            if normalize_city(tr["city"]) == dest
            and tr["status"] == "available"
            and (not target_hotel_name or target_hotel_name.lower() in tr["to"].lower())
        ]
        exact = [tr for tr in matching_trfs if hub.lower() in tr["from"].lower()]
        pool = exact or matching_trfs
        chosen_tr = None
        chosen_slot = None
        for tr in pool:
            slots = [s for s in tr["available_slots"] if _hhmm_min(s) >= arr_min + 10]
            if slots:
                chosen_tr = tr
                chosen_slot = slots[0]
                break
        if chosen_tr and chosen_slot:
            end_hhmm = _min_to_hhmm(_hhmm_min(chosen_slot) + int(chosen_tr["duration_minutes"]))
            effective_trf_end_min = _hhmm_min(end_hhmm)
            new_trf_b = copy.deepcopy(trf_b)
            new_trf_b["title"] = f"Transfer: {chosen_tr['from']} -> {chosen_tr['to']} ({chosen_tr['provider']})"
            new_trf_b["date"] = arr_date
            new_trf_b["start_time"] = f"{arr_date}T{chosen_slot}:00+05:30"
            new_trf_b["end_time"] = f"{arr_date}T{end_hhmm}:00+05:30"
            new_trf_b["source_record_id"] = chosen_tr["transfer_id"]
            new_trf_b["cost_inr"] = float(chosen_tr["price_inr"])
            new_trf_b["status"] = "proposed"
            new_trf_b["details"] = {"purpose": "arrival", "duration_minutes": chosen_tr["duration_minutes"]}
            if (
                new_trf_b["source_record_id"] != trf_b["source_record_id"]
                or new_trf_b["start_time"] != trf_b["start_time"]
                or new_trf_b["date"] != trf_b["date"]
            ):
                changes.append(
                    {
                        "change_item_id": f"{option_id}_CHG_TRANSFER",
                        "booking_id": trf_b["booking_id"],
                        "booking_type": "transfer",
                        "action": "reschedule",
                        "summary": (
                            f"Update arrival transfer to {chosen_tr['transfer_id']} ({chosen_tr['from']} -> {chosen_tr['to']}) "
                            f"at {chosen_slot} on {arr_date}"
                        ),
                        "cost_delta_inr": round(float(chosen_tr["price_inr"]) - float(trf_b["cost_inr"]), 2),
                        "new_booking": new_trf_b,
                    }
                )
                for idx, b in enumerate(simulated_bookings):
                    if b["booking_id"] == trf_b["booking_id"]:
                        simulated_bookings[idx] = new_trf_b

    # 4. Check dependent same-day activities / fixed events
    day_acts = [d for d in dependents if d["booking_type"] in ("activity", "fixed_event")]
    earliest_act_min = effective_trf_end_min + 15
    for act_b in day_acts:
        act_start_min = _hhmm_min(_hhmm(act_b["start_time"]))
        if act_b["date"] == arr_date and act_start_min < earliest_act_min:
            # Try moving to next day at same slot if within trip dates
            next_day_dt = datetime.fromisoformat(arr_date) + timedelta(days=1)
            next_day = next_day_dt.strftime("%Y-%m-%d")
            if next_day < trip["end_date"]:
                new_act_b = copy.deepcopy(act_b)
                slot_hhmm = _hhmm(act_b["start_time"])
                end_hhmm = _hhmm(act_b["end_time"])
                new_act_b["date"] = next_day
                new_act_b["start_time"] = f"{next_day}T{slot_hhmm}:00+05:30"
                new_act_b["end_time"] = f"{next_day}T{end_hhmm}:00+05:30"
                new_act_b["depends_on"] = []
                new_act_b["status"] = "proposed"
                changes.append(
                    {
                        "change_item_id": f"{option_id}_CHG_{act_b['booking_id']}",
                        "booking_id": act_b["booking_id"],
                        "booking_type": act_b["booking_type"],
                        "action": "reschedule",
                        "summary": f"Reschedule '{act_b['title']}' from {arr_date} {slot_hhmm} to {next_day} {slot_hhmm} due to later arrival",
                        "cost_delta_inr": 0.0,
                        "new_booking": new_act_b,
                    }
                )
                for idx, b in enumerate(simulated_bookings):
                    if b["booking_id"] == act_b["booking_id"]:
                        simulated_bookings[idx] = new_act_b

    # Validate full simulated itinerary
    prefs_map = {p["key"]: p["value"] for p in trip.get("preferences", [])}
    import json as _json
    fixed_events_raw = []
    if "fixed_events" in prefs_map:
        try:
            fixed_events_raw = _json.loads(prefs_map["fixed_events"])
        except Exception:
            fixed_events_raw = []

    trip_meta = {
        "travellers": travellers,
        "budget_inr": float(trip["budget_inr"]),
        "mobility_need": prefs_map.get("mobility_need", "moderate"),
        "start_date": trip["start_date"],
        "fixed_events": fixed_events_raw,
    }
    validation = validate_itinerary(simulated_bookings, trip_meta, ds)
    budget = calculate_budget(simulated_bookings, float(trip["budget_inr"]), travellers)
    total_delta = round(sum(c["cost_delta_inr"] for c in changes), 2)

    return {
        "option_id": option_id,
        "title": f"Switch to {candidate_t['transport_id']} ({candidate_t['operator']} {candidate_t['service_number']}, {_hhmm(new_dep)}->{_hhmm(new_arr)})",
        "feasible": validation["valid"],
        "validation": validation,
        "budget": budget,
        "cost_delta_inr": total_delta,
        "changes": changes,
        "preserved_booking_ids": preserved_ids,
        "simulated_bookings": simulated_bookings,
    }


def _build_option_for_hotel(
    option_id: str,
    candidate_h: dict[str, Any],
    target_booking: dict[str, Any],
    current_bookings: list[dict[str, Any]],
    trip: dict[str, Any],
    ds: DataService,
) -> dict[str, Any]:
    """Swap only the hotel (and arrival transfer destination if needed), preserving flights and activities."""
    travellers = int(trip["travellers"])
    nights = int(target_booking.get("details", {}).get("nights", 1))
    rooms_needed = max(1, -(-travellers // int(candidate_h["max_guests_per_room"])))
    new_h_cost = float(candidate_h["nightly_rate_inr"]) * nights * rooms_needed
    old_h_cost = float(target_booking["cost_inr"])

    simulated_bookings = copy.deepcopy(current_bookings)
    changes: list[dict[str, Any]] = []

    new_h_b = copy.deepcopy(target_booking)
    new_h_b["title"] = f"{candidate_h['name']} ({candidate_h['area']}, {nights} nights)"
    new_h_b["location"] = f"{candidate_h['area']}, {candidate_h['city']}"
    new_h_b["source_record_id"] = candidate_h["hotel_id"]
    new_h_b["cost_inr"] = new_h_cost
    new_h_b["status"] = "proposed"
    new_h_b["details"] = {
        **target_booking.get("details", {}),
        "nightly_rate_inr": candidate_h["nightly_rate_inr"],
        "rooms_needed": rooms_needed,
        "no_show_cutoff": candidate_h["no_show_cutoff"],
        "late_checkin_until": candidate_h["late_checkin_until"],
    }
    changes.append(
        {
            "change_item_id": f"{option_id}_CHG_HOTEL",
            "booking_id": target_booking["booking_id"],
            "booking_type": "hotel",
            "action": "replace",
            "summary": (
                f"Switch hotel to {candidate_h['name']} ({candidate_h['area']}, "
                f"cutoff {candidate_h['no_show_cutoff']}, INR {new_h_cost:,.0f})"
            ),
            "cost_delta_inr": round(new_h_cost - old_h_cost, 2),
            "new_booking": new_h_b,
        }
    )
    for idx, b in enumerate(simulated_bookings):
        if b["booking_id"] == target_booking["booking_id"]:
            simulated_bookings[idx] = new_h_b

    # Update arrival transfer only if needed to match the new hotel
    touched_ids = {target_booking["booking_id"]}
    outbound = next((b for b in current_bookings if b["booking_type"] == "transport" and b.get("details", {}).get("leg") == "outbound"), None)
    trf_b = next((b for b in current_bookings if b["booking_type"] == "transfer" and b.get("details", {}).get("purpose") == "arrival"), None)
    if trf_b and outbound:
        arr_date = outbound.get("details", {}).get("arrival_date", outbound["date"])
        arr_min = _hhmm_min(_hhmm(outbound["end_time"]))
        dest = normalize_city(trip["destination_city"])
        matching_trfs = [
            tr for tr in ds.get_transfers()
            if normalize_city(tr["city"]) == dest
            and tr["status"] == "available"
            and candidate_h["name"].lower() in tr["to"].lower()
        ]
        for tr in matching_trfs:
            slots = [s for s in tr["available_slots"] if _hhmm_min(s) >= arr_min + 10]
            if slots:
                chosen_slot = slots[0]
                end_hhmm = _min_to_hhmm(_hhmm_min(chosen_slot) + int(tr["duration_minutes"]))
                new_trf = copy.deepcopy(trf_b)
                new_trf["title"] = f"Transfer: {tr['from']} -> {tr['to']} ({tr['provider']})"
                new_trf["start_time"] = f"{arr_date}T{chosen_slot}:00+05:30"
                new_trf["end_time"] = f"{arr_date}T{end_hhmm}:00+05:30"
                new_trf["source_record_id"] = tr["transfer_id"]
                new_trf["cost_inr"] = float(tr["price_inr"])
                new_trf["status"] = "proposed"
                new_trf["details"] = {"purpose": "arrival", "duration_minutes": tr["duration_minutes"]}
                touched_ids.add(trf_b["booking_id"])
                changes.append(
                    {
                        "change_item_id": f"{option_id}_CHG_TRANSFER",
                        "booking_id": trf_b["booking_id"],
                        "booking_type": "transfer",
                        "action": "replace",
                        "summary": f"Update arrival transfer to {tr['transfer_id']} ({tr['from']} -> {tr['to']} at {chosen_slot})",
                        "cost_delta_inr": round(float(tr["price_inr"]) - float(trf_b["cost_inr"]), 2),
                        "new_booking": new_trf,
                    }
                )
                for idx, b in enumerate(simulated_bookings):
                    if b["booking_id"] == trf_b["booking_id"]:
                        simulated_bookings[idx] = new_trf
                break

    preserved_ids = [b["booking_id"] for b in current_bookings if b["booking_id"] not in touched_ids]

    import json as _json
    prefs_map = {p["key"]: p["value"] for p in trip.get("preferences", [])}
    fixed_events_raw = []
    if "fixed_events" in prefs_map:
        try:
            fixed_events_raw = _json.loads(prefs_map["fixed_events"])
        except Exception:
            fixed_events_raw = []
    trip_meta = {
        "travellers": travellers,
        "budget_inr": float(trip["budget_inr"]),
        "mobility_need": prefs_map.get("mobility_need", "moderate"),
        "start_date": trip["start_date"],
        "fixed_events": fixed_events_raw,
    }
    validation = validate_itinerary(simulated_bookings, trip_meta, ds)
    budget = calculate_budget(simulated_bookings, float(trip["budget_inr"]), travellers)
    total_delta = round(sum(c["cost_delta_inr"] for c in changes), 2)

    return {
        "option_id": option_id,
        "title": f"Hotel: {candidate_h['name']} ({candidate_h['area']}, INR {new_h_cost:,.0f})",
        "feasible": validation["valid"],
        "validation": validation,
        "budget": budget,
        "cost_delta_inr": total_delta,
        "changes": changes,
        "preserved_booking_ids": preserved_ids,
        "simulated_bookings": simulated_bookings,
    }


def run_disruption_workflow(
    trip_id: str,
    message: str,
    repo: TripRepository,
    data_service: DataService | None = None,
    llm: LLMProvider | None = None,
) -> dict[str, Any]:
    """Analyze disruption, trace dependencies, propose partial replan options without mutating approved state."""
    ds = data_service or DataService()
    llm_client = llm or LLMProvider()
    tracer = TraceManager(repo)
    run_id = tracer.new_run_id("DISR")

    trip = repo.get_trip(trip_id)
    version = repo.get_trip_version(trip_id)
    if not trip or not version:
        raise ValueError(f"Trip {trip_id} not found or has no saved version.")

    bookings = version["bookings"]

    # Step 1: Interpret Disruption
    with tracer.trace_step(run_id, "disruption", "interpret_disruption", trip_id=trip_id) as tctx:
        event, llm_resp = interpret_disruption(message, bookings, llm=llm_client)
        tctx["metadata"] = event.model_dump()
    if llm_resp:
        tracer.record_llm_attempts(run_id, "disruption", "interpret_disruption", llm_resp, trip_id=trip_id)

    target_booking = next((b for b in bookings if b["booking_id"] == event.target_booking_id), None)
    if not target_booking:
        return {
            "run_id": run_id,
            "change_id": None,
            "event": event.model_dump(),
            "affected_bookings": [],
            "preserved_bookings": [b["booking_id"] for b in bookings],
            "options": [],
            "recommended_option_id": "",
            "no_good_option": True,
            "reason": "Could not match disruption notice to an active booking in this trip.",
        }

    # Step 2: Traverse Dependencies
    with tracer.trace_step(run_id, "disruption", "traverse_dependencies", trip_id=trip_id) as tctx:
        dependents = find_dependents(target_booking["booking_id"], bookings)
        affected_list = [
            {
                "booking_id": target_booking["booking_id"],
                "booking_type": target_booking["booking_type"],
                "title": target_booking["title"],
                "impact": "Direct disruption target",
            }
        ] + [
            {
                "booking_id": d["booking_id"],
                "booking_type": d["booking_type"],
                "title": d["title"],
                "impact": f"Downstream dependent on {target_booking['booking_id']}",
            }
            for d in dependents
        ]
        tctx["metadata"] = {"affected_count": len(affected_list)}

    # Step 3: Generate Alternatives & Partial Replan
    options: list[dict[str, Any]] = []
    with tracer.trace_step(run_id, "disruption", "generate_partial_replans", trip_id=trip_id) as tctx:
        if target_booking["booking_type"] == "transport":
            orig_rec = ds.find_transport_by_id(target_booking["source_record_id"])
            o_codes = set(city_codes(trip["origin_city"]))
            d_codes = set(city_codes(trip["destination_city"]))
            if target_booking.get("details", {}).get("leg") == "return":
                o_codes, d_codes = d_codes, o_codes

            orig_dep_min = _hhmm_min(_hhmm(target_booking["start_time"]))
            cands = []
            for t in ds.get_transport():
                if t["transport_id"] == target_booking["source_record_id"]:
                    continue
                if t["status"] == "cancelled" or int(t["seats_available"]) < int(trip["travellers"]):
                    continue
                if t["origin"] in o_codes and t["destination"] in d_codes and t["departure"][:10] == target_booking["date"]:
                    # If missed departure, candidate must depart AFTER original departure
                    if event.disruption_type == "missed_departure" and _hhmm_min(_hhmm(t["departure"])) <= orig_dep_min:
                        continue
                    cands.append(t)

            cands.sort(key=lambda x: (x["arrival"], x["price_inr"]))
            for idx, cand in enumerate(cands[:3], start=1):
                opt = _build_option_for_transport(
                    option_id=f"OPT_{idx}",
                    candidate_t=cand,
                    target_booking=target_booking,
                    current_bookings=bookings,
                    dependents=dependents,
                    trip=trip,
                    disruption_type=event.disruption_type,
                    ds=ds,
                )
                options.append(opt)
        elif target_booking["booking_type"] == "hotel":
            dest = normalize_city(trip["destination_city"])
            travellers = int(trip["travellers"])
            req_name = (event.requested_replacement or "").lower()
            h_cands = [
                h for h in ds.get_hotels()
                if normalize_city(h["city"]) == dest
                and h["hotel_id"] != target_booking["source_record_id"]
                and int(h["rooms_available"]) >= max(1, -(-travellers // int(h["max_guests_per_room"])))
            ]
            # Put any hotel explicitly named by customer first, then sort by cost/rating
            h_cands.sort(
                key=lambda h: (
                    0 if (req_name and (req_name in h["name"].lower() or req_name in h["hotel_id"].lower())) else 1,
                    h["nightly_rate_inr"],
                )
            )
            for idx, cand_h in enumerate(h_cands[:3], start=1):
                options.append(
                    _build_option_for_hotel(
                        option_id=f"OPT_{idx}",
                        candidate_h=cand_h,
                        target_booking=target_booking,
                        current_bookings=bookings,
                        trip=trip,
                        ds=ds,
                    )
                )

        tctx["metadata"] = {"options_generated": len(options), "feasible": sum(1 for o in options if o["feasible"])}

    # Step 4: Rank & Recommend
    feasible_opts = [o for o in options if o["feasible"]]
    no_good_option = len(feasible_opts) == 0
    recommended_id = ""
    recommendation_reason = ""
    if feasible_opts:
        feasible_opts.sort(key=lambda o: (len(o["changes"]), o["cost_delta_inr"]))
        best = feasible_opts[0]
        recommended_id = best["option_id"]
        recommendation_reason = (
            f"Recommended {best['option_id']} ({best['title']}): passes all schedule, hotel cutoff, "
            f"transfer, and fixed-event checks with {len(best['changes'])} targeted change(s) "
            f"and cost delta INR {best['cost_delta_inr']:+,.0f}."
        )
    else:
        recommendation_reason = (
            "NO GOOD OPTION FOUND: No available replacement keeps all itinerary constraints satisfied. "
            "See validation errors on evaluated candidates below."
        )

    change_id = f"CHG_{uuid.uuid4().hex[:8].upper()}"
    repo.save_change_proposal(
        change_id=change_id,
        trip_id=trip_id,
        trigger_type=event.disruption_type,
        trigger_text=message,
        version_before=version["version_number"],
        affected_bookings=affected_list,
        options_offered=[
            {
                "option_id": o["option_id"],
                "title": o["title"],
                "feasible": o["feasible"],
                "cost_delta_inr": o["cost_delta_inr"],
                "validation": o["validation"],
                "changes": [
                    {k: v for k, v in c.items() if k != "new_booking"}
                    for c in o["changes"]
                ],
                "preserved_booking_ids": o["preserved_booking_ids"],
            }
            for o in options
        ],
        recommended_option_id=recommended_id,
    )

    return {
        "run_id": run_id,
        "change_id": change_id,
        "version_before": version["version_number"],
        "event": event.model_dump(),
        "target_booking": target_booking,
        "affected_bookings": affected_list,
        "preserved_bookings": [
            b["booking_id"] for b in bookings
            if b["booking_id"] != target_booking["booking_id"]
            and b["booking_id"] not in {d["booking_id"] for d in dependents}
        ],
        "options": options,
        "recommended_option_id": recommended_id,
        "recommendation_reason": recommendation_reason,
        "no_good_option": no_good_option,
    }
