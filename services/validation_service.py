"""Deterministic itinerary conflict, dependency, capacity, and budget validator."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from services.budget_service import calculate_budget
from services.data_service import DataService


def _hhmm_to_min(hhmm: str) -> int:
    parts = hhmm.strip().split(":")
    return int(parts[0]) * 60 + int(parts[1])


def _extract_hhmm(iso_or_hhmm: str) -> str:
    if "T" in iso_or_hhmm:
        return iso_or_hhmm.split("T", 1)[1][:5]
    return iso_or_hhmm[:5]


def validate_itinerary(
    bookings: list[dict[str, Any]],
    trip_meta: dict[str, Any],
    data_service: DataService | None = None,
) -> dict[str, Any]:
    """Run deterministic checks on transport, hotel check-in, transfers, fixed events, overlaps, and budget."""
    ds = data_service or DataService()
    errors: list[str] = []
    warnings: list[str] = []
    checks_run: list[str] = []

    travellers = int(trip_meta.get("travellers", 1))
    budget_inr = float(trip_meta.get("budget_inr", 0))
    mobility_need = str(trip_meta.get("mobility_need", "moderate")).lower()
    active = [b for b in bookings if b.get("status") not in ("cancelled", "missed", "rejected")]

    # 1. Outbound and return transport presence and availability
    checks_run.append("transport_availability")
    outbound = next((b for b in active if b.get("booking_type") == "transport" and b.get("details", {}).get("leg") == "outbound"), None)
    inbound = next((b for b in active if b.get("booking_type") == "transport" and b.get("details", {}).get("leg") == "return"), None)
    if not outbound:
        errors.append("No active outbound transport booking in itinerary.")
    else:
        src = ds.find_transport_by_id(outbound["source_record_id"])
        if src:
            if src["status"] == "cancelled":
                errors.append(f"Outbound transport {src['transport_id']} is cancelled.")
            if int(src["seats_available"]) < travellers:
                errors.append(f"Insufficient seats on {src['transport_id']} ({src['seats_available']} < {travellers}).")
        earliest = trip_meta.get("earliest_departure_time")
        if earliest and outbound["date"] == trip_meta.get("start_date"):
            if _hhmm_to_min(_extract_hhmm(outbound["start_time"])) < _hhmm_to_min(earliest):
                errors.append(
                    f"Outbound {outbound['booking_id']} departs at {_extract_hhmm(outbound['start_time'])}, before earliest allowed {earliest}."
                )

    if inbound:
        src_in = ds.find_transport_by_id(inbound["source_record_id"])
        if src_in and src_in["status"] == "cancelled":
            errors.append(f"Return transport {src_in['transport_id']} is cancelled.")

    # 2. Hotel capacity, dates, and late arrival / no-show cutoff
    checks_run.append("hotel_no_show_and_capacity")
    hotels = [b for b in active if b.get("booking_type") == "hotel"]
    arrival_transfers = [
        b for b in active
        if b.get("booking_type") == "transfer" and b.get("details", {}).get("purpose") == "arrival"
    ]
    if hotels and outbound:
        hotel_b = hotels[0]
        h_rec = ds.find_hotel_by_id(hotel_b["source_record_id"])
        arr_date = outbound["details"].get("arrival_date", outbound["date"])
        arr_hhmm = _extract_hhmm(outbound["end_time"])
        arr_min = _hhmm_to_min(arr_hhmm)

        # Check arrival transfer alignment
        checks_run.append("transfer_alignment")
        transfer_duration = 0
        if arrival_transfers:
            trf_b = arrival_transfers[0]
            trf_rec = ds.find_transfer_by_id(trf_b["source_record_id"])
            if trf_rec:
                if trf_rec["status"] != "available":
                    errors.append(f"Arrival transfer {trf_rec['transfer_id']} is {trf_rec['status']}.")
                transfer_duration = int(trf_rec["duration_minutes"])
            if trf_b["date"] != arr_date:
                errors.append(
                    f"Wrong-day transfer: {trf_b['booking_id']} scheduled on {trf_b['date']} but transport arrives on {arr_date}."
                )
            elif _hhmm_to_min(_extract_hhmm(trf_b["start_time"])) < arr_min:
                errors.append(
                    f"Impossible transfer: {trf_b['booking_id']} departs at {_extract_hhmm(trf_b['start_time'])} before arrival at {arr_hhmm}."
                )

        if h_rec:
            rooms_needed = max(1, -(-travellers // int(h_rec["max_guests_per_room"])))
            if int(h_rec["rooms_available"]) < rooms_needed:
                errors.append(f"Hotel {h_rec['name']} lacks rooms ({h_rec['rooms_available']} < {rooms_needed}).")
            est_hotel_arr_min = (
                _hhmm_to_min(_extract_hhmm(arrival_transfers[0]["end_time"]))
                if arrival_transfers
                else arr_min + transfer_duration
            )
            cutoff_min = _hhmm_to_min(h_rec["no_show_cutoff"])
            if arr_date == hotel_b["date"] and est_hotel_arr_min > cutoff_min:
                errors.append(
                    f"Hotel no-show conflict: estimated arrival at {est_hotel_arr_min // 60:02d}:{est_hotel_arr_min % 60:02d} exceeds {h_rec['name']} no-show cutoff ({h_rec['no_show_cutoff']})."
                )
            elif arr_date == hotel_b["date"] and est_hotel_arr_min > _hhmm_to_min("21:00"):
                warnings.append(
                    f"Late hotel check-in (~{est_hotel_arr_min // 60:02d}:{est_hotel_arr_min % 60:02d}); advance notice to {h_rec['name']} recommended (cutoff {h_rec['no_show_cutoff']})."
                )

    # 3. Fixed events & same-day arrival conflicts + overlaps + mobility
    checks_run.append("fixed_events_and_overlaps")
    timed_items = [
        b for b in active
        if b.get("booking_type") in ("activity", "fixed_event")
    ]
    # Ensure required fixed events were not silently dropped
    for fe in trip_meta.get("fixed_events", []):
        fe_title = str(fe.get("title", "")).lower()
        if not any(fe_title in b["title"].lower() or b["title"].lower() in fe_title for b in timed_items):
            errors.append(f"Fixed event '{fe.get('title')}' is missing from the active itinerary.")

    if outbound:
        arr_date = outbound["details"].get("arrival_date", outbound["date"])
        arr_min = _hhmm_to_min(_extract_hhmm(outbound["end_time"]))
        trf_buf = int(arrival_transfers[0]["details"].get("duration_minutes", 45)) if arrival_transfers else 45
        earliest_activity_min = arr_min + trf_buf + 15
        for item in timed_items:
            if item["date"] == arr_date:
                item_start = _hhmm_to_min(_extract_hhmm(item["start_time"]))
                if item_start < earliest_activity_min:
                    errors.append(
                        f"Arrival conflict: '{item['title']}' starts at {_extract_hhmm(item['start_time'])} on {item['date']}, before traveller can arrive and reach venue (~{earliest_activity_min // 60:02d}:{earliest_activity_min % 60:02d})."
                    )

    # Activity capacity, mobility, and same-day overlaps
    by_day: dict[str, list[dict[str, Any]]] = {}
    for item in timed_items:
        by_day.setdefault(item["date"], []).append(item)
        if item.get("booking_type") == "activity":
            act_rec = ds.find_activity_by_id(item["source_record_id"])
            if act_rec:
                if int(act_rec["capacity_per_slot"]) < travellers:
                    errors.append(f"Activity {act_rec['name']} capacity ({act_rec['capacity_per_slot']}) < {travellers}.")
                if mobility_need == "easy" and act_rec["mobility_level"] == "challenging":
                    errors.append(f"Mobility mismatch: {act_rec['name']} is 'challenging' for 'easy' mobility need.")

    for day, items in by_day.items():
        items_sorted = sorted(items, key=lambda x: _hhmm_to_min(_extract_hhmm(x["start_time"])))
        for idx in range(len(items_sorted) - 1):
            cur = items_sorted[idx]
            nxt = items_sorted[idx + 1]
            cur_end = _hhmm_to_min(_extract_hhmm(cur["end_time"]))
            nxt_start = _hhmm_to_min(_extract_hhmm(nxt["start_time"]))
            if cur_end > nxt_start:
                errors.append(
                    f"Schedule overlap on {day}: '{cur['title']}' ends at {_extract_hhmm(cur['end_time'])} after '{nxt['title']}' starts at {_extract_hhmm(nxt['start_time'])}."
                )

    # 4. Budget calculation check
    checks_run.append("budget_verification")
    budget_summary = calculate_budget(bookings, budget_inr, travellers)
    if budget_inr > 0 and not budget_summary["within_budget"]:
        warnings.append(
            f"Total cost INR {budget_summary['total_cost_inr']:,.0f} exceeds target budget INR {budget_inr:,.0f} by INR {budget_summary['shortfall_inr']:,.0f}."
        )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "checks_run": checks_run,
        "budget_total_inr": budget_summary["total_cost_inr"],
    }
