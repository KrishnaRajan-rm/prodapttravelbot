"""Itinerary Builder Agent: assembles bookings with explicit dependency links and chronological days."""
from __future__ import annotations

import json
from typing import Any

from agents.request_agent import TripRequest
from config.settings import get_settings
from services.budget_service import calculate_budget
from services.llm_provider import LLMProvider, LLMResponse


def build_bookings_and_itinerary(
    request: TripRequest,
    transport_res: dict[str, Any],
    hotel_res: dict[str, Any],
    act_res: dict[str, Any],
    llm: LLMProvider | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any], LLMResponse | None]:
    """Assemble normalized booking records (with depends_on), deterministic budget, and day-by-day view."""
    bookings: list[dict[str, Any]] = []
    outbound = transport_res.get("outbound")
    inbound = transport_res.get("return")
    hotel = hotel_res.get("hotel")

    outbound_bid = "BOOK_OUTBOUND_01"
    arrival_trf_bid = "BOOK_TRF_ARRIVAL_01"
    hotel_bid = "BOOK_HOTEL_01"
    return_bid = "BOOK_RETURN_01"

    if outbound:
        bookings.append(
            {
                "booking_id": outbound_bid,
                "booking_type": "transport",
                "title": f"{outbound['operator']} {outbound['service_number']} ({outbound['origin']} -> {outbound['destination']})",
                "date": outbound["departure"][:10],
                "start_time": outbound["departure"],
                "end_time": outbound["arrival"],
                "location": f"{outbound['origin']} -> {outbound['destination']}",
                "status": "proposed",
                "depends_on": [],
                "changeable": bool(outbound.get("changeable", True)),
                "source_record_id": outbound["transport_id"],
                "cost_inr": float(outbound["price_inr"]) * request.travellers,
                "details": {
                    "leg": "outbound",
                    "mode": outbound["mode"],
                    "arrival_date": outbound["arrival"][:10],
                    "price_per_person_inr": outbound["price_inr"],
                    "travellers": request.travellers,
                },
            }
        )

    has_arr_trf = False
    for idx, trf_item in enumerate(act_res.get("transfers", []), start=1):
        trf = trf_item["transfer"]
        bid = arrival_trf_bid if trf_item["purpose"] == "arrival" else f"BOOK_TRF_{idx:02d}"
        if trf_item["purpose"] == "arrival":
            has_arr_trf = True
        bookings.append(
            {
                "booking_id": bid,
                "booking_type": "transfer",
                "title": f"Transfer: {trf['from']} -> {trf['to']} ({trf['provider']})",
                "date": trf_item["date"],
                "start_time": trf_item["start_time"],
                "end_time": trf_item["end_time"],
                "location": trf["city"],
                "status": "proposed",
                "depends_on": [outbound_bid] if trf_item["purpose"] == "arrival" and outbound else [],
                "changeable": True,
                "source_record_id": trf["transfer_id"],
                "cost_inr": float(trf["price_inr"]),
                "details": {
                    "purpose": trf_item["purpose"],
                    "duration_minutes": trf["duration_minutes"],
                },
            }
        )

    if hotel:
        deps = [outbound_bid] if outbound else []
        if has_arr_trf:
            deps.append(arrival_trf_bid)
        check_in_date = hotel["check_in_date"]
        bookings.append(
            {
                "booking_id": hotel_bid,
                "booking_type": "hotel",
                "title": f"{hotel['name']} ({hotel['area']}, {hotel['nights']} nights)",
                "date": check_in_date,
                "start_time": f"{check_in_date}T{hotel['check_in']}:00+05:30",
                "end_time": f"{request.end_date}T{hotel['check_out']}:00+05:30",
                "location": f"{hotel['area']}, {hotel['city']}",
                "status": "proposed",
                "depends_on": deps,
                "changeable": bool(hotel.get("changeable", True)),
                "source_record_id": hotel["hotel_id"],
                "cost_inr": float(hotel["stay_cost_inr"]),
                "details": {
                    "nights": hotel["nights"],
                    "rooms_needed": hotel["rooms_needed"],
                    "nightly_rate_inr": hotel["nightly_rate_inr"],
                    "no_show_cutoff": hotel["no_show_cutoff"],
                    "late_checkin_until": hotel["late_checkin_until"],
                },
            }
        )

    arr_date = outbound["arrival"][:10] if outbound else request.start_date
    for idx, act_item in enumerate(act_res.get("activities", []), start=1):
        rec = act_item["record"]
        is_fixed = act_item["is_fixed"]
        btype = "fixed_event" if act_item["kind"] == "fixed_event" else "activity"
        deps = []
        if act_item["date"] == arr_date and outbound:
            deps.append(outbound_bid)
            if has_arr_trf:
                deps.append(arrival_trf_bid)
        bookings.append(
            {
                "booking_id": f"BOOK_ACT_{idx:02d}",
                "booking_type": btype,
                "title": rec["name"],
                "date": act_item["date"],
                "start_time": act_item["start_time"],
                "end_time": act_item["end_time"],
                "location": f"{rec['area']}, {rec['city']}",
                "status": "proposed",
                "depends_on": deps,
                "changeable": not is_fixed,
                "source_record_id": rec["activity_id"],
                "cost_inr": float(rec["price_per_person_inr"]) * request.travellers,
                "details": {
                    "fixed_schedule": is_fixed,
                    "reason": act_item["reason"],
                    "price_per_person_inr": rec["price_per_person_inr"],
                },
            }
        )

    if inbound:
        bookings.append(
            {
                "booking_id": return_bid,
                "booking_type": "transport",
                "title": f"{inbound['operator']} {inbound['service_number']} ({inbound['origin']} -> {inbound['destination']})",
                "date": inbound["departure"][:10],
                "start_time": inbound["departure"],
                "end_time": inbound["arrival"],
                "location": f"{inbound['origin']} -> {inbound['destination']}",
                "status": "proposed",
                "depends_on": [],
                "changeable": bool(inbound.get("changeable", True)),
                "source_record_id": inbound["transport_id"],
                "cost_inr": float(inbound["price_inr"]) * request.travellers,
                "details": {
                    "leg": "return",
                    "mode": inbound["mode"],
                    "arrival_date": inbound["arrival"][:10],
                    "price_per_person_inr": inbound["price_inr"],
                    "travellers": request.travellers,
                },
            }
        )

    budget = calculate_budget(bookings, request.budget_inr, request.travellers)

    # Group chronologically by day
    days_map: dict[str, list[dict[str, Any]]] = {}
    for b in bookings:
        if b.get("status") in ("cancelled", "missed", "rejected"):
            continue
        days_map.setdefault(b["date"], []).append(b)
    days = []
    for d in sorted(days_map.keys()):
        items = sorted(days_map[d], key=lambda x: x["start_time"])
        days.append({"date": d, "items": items})

    preference_decisions = (
        transport_res.get("notes", [])
        + hotel_res.get("notes", [])
        + act_res.get("preference_decisions", [])
    )

    overview = (
        f"Simulated {request.origin_city} to {request.destination_city} itinerary "
        f"({request.start_date} to {request.end_date}) for {request.travellers} traveller(s). "
        f"Estimated total: INR {budget['total_cost_inr']:,.0f} against budget INR {request.budget_inr:,.0f}. "
        f"Awaiting customer approval before simulated booking."
    )
    llm_resp: LLMResponse | None = None
    if llm is not None:
        prompt_path = get_settings().prompts_dir / "itinerary_prompt.txt"
        sys_p = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else "Summarize trip."
        llm_resp = llm.generate(
            sys_p,
            json.dumps({"days": days, "budget": budget, "preference_decisions": preference_decisions}),
            prompt_version="itin-v1.0",
        )
        if llm_resp.ok and llm_resp.text:
            overview = llm_resp.text

    itinerary = {
        "overview": overview,
        "days": days,
        "preference_decisions": preference_decisions,
        "assumptions": request.assumptions,
        "missing_info": request.missing_info,
    }
    return bookings, itinerary, budget, llm_resp
