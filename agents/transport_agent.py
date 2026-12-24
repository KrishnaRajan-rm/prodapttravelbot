"""Transport Agent: selects feasible outbound and return transport from synthetic inventory."""
from __future__ import annotations

from typing import Any

from agents.request_agent import TripRequest
from services.data_service import DataService, city_codes


def _hhmm(iso_ts: str) -> str:
    return iso_ts.split("T", 1)[1][:5]


def _hhmm_min(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def select_transport(request: TripRequest, data_service: DataService) -> dict[str, Any]:
    """Select outbound and return transport respecting route, seats, time windows, and fixed events."""
    all_t = data_service.get_transport()
    o_codes = set(city_codes(request.origin_city))
    d_codes = set(city_codes(request.destination_city))

    # Outbound candidates
    outbound_cands: list[dict[str, Any]] = []
    for t in all_t:
        if t["origin"] in o_codes and t["destination"] in d_codes:
            if t["status"] == "cancelled" or int(t["seats_available"]) < request.travellers:
                continue
            if request.preferred_modes and t["mode"] not in request.preferred_modes:
                continue
            dep_date = t["departure"][:10]
            if dep_date != request.start_date:
                continue
            if request.earliest_departure_time:
                if _hhmm_min(_hhmm(t["departure"])) < _hhmm_min(request.earliest_departure_time):
                    continue
            outbound_cands.append(t)

    # Sort outbound: if morning preference or day-0 fixed event, prefer earlier feasible arrival; else balance price
    has_day0_event = any(fe.date == request.start_date or fe.day_offset == 0 for fe in request.fixed_events)
    if "morning" in request.preferences or has_day0_event:
        outbound_cands.sort(key=lambda x: (x["arrival"], x["price_inr"]))
    else:
        # Check if budget is tight (e.g., INR 30,000 -> prefer economical or good time fit)
        outbound_cands.sort(key=lambda x: (x["price_inr"] * request.travellers, x["arrival"]))

    selected_out = outbound_cands[0] if outbound_cands else None

    # Return candidates
    return_cands: list[dict[str, Any]] = []
    for t in all_t:
        if t["origin"] in d_codes and t["destination"] in o_codes:
            if t["status"] == "cancelled" or int(t["seats_available"]) < request.travellers:
                continue
            if request.preferred_modes and t["mode"] not in request.preferred_modes:
                continue
            if t["departure"][:10] == request.end_date:
                return_cands.append(t)

    if request.return_by_night:
        # Prefer arrival on end_date before 23:30
        same_day = [t for t in return_cands if t["arrival"][:10] == request.end_date]
        if same_day:
            same_day.sort(key=lambda x: (x["price_inr"], x["arrival"]))
            return_cands = same_day + [t for t in return_cands if t not in same_day]
    else:
        return_cands.sort(key=lambda x: (x["price_inr"], x["departure"]))

    selected_ret = return_cands[0] if return_cands else None

    notes: list[str] = []
    if selected_out and request.earliest_departure_time:
        notes.append(
            f"Outbound {selected_out['transport_id']} departs at {_hhmm(selected_out['departure'])}, respecting earliest departure {request.earliest_departure_time}."
        )
    if selected_out and has_day0_event:
        notes.append(f"Selected earliest feasible arrival ({selected_out['transport_id']}) to accommodate Day 1 fixed schedule.")

    return {
        "outbound": selected_out,
        "return": selected_ret,
        "outbound_alternatives": outbound_cands,
        "return_alternatives": return_cands,
        "notes": notes,
    }
