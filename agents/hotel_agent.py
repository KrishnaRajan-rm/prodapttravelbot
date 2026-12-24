"""Hotel Agent: selects accommodation matching city, capacity, check-in cutoff, and budget."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from agents.request_agent import TripRequest
from services.data_service import DataService, normalize_city


def _hhmm_min(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def select_hotel(
    request: TripRequest,
    outbound_transport: dict[str, Any] | None,
    data_service: DataService,
    transport_cost_inr: float = 0.0,
) -> dict[str, Any]:
    """Choose best hotel for destination city, respecting arrival cutoff, capacity, and remaining budget."""
    dest = normalize_city(request.destination_city)
    check_in_date = (
        outbound_transport["arrival"][:10] if outbound_transport else request.start_date
    )
    nights = max(
        1,
        (datetime.fromisoformat(request.end_date) - datetime.fromisoformat(check_in_date)).days,
    )
    arr_hhmm = outbound_transport["arrival"].split("T", 1)[1][:5] if outbound_transport else "12:00"
    est_hotel_min = _hhmm_min(arr_hhmm) + 45

    candidates: list[dict[str, Any]] = []
    for h in data_service.get_hotels():
        if normalize_city(h["city"]) != dest:
            continue
        rooms_needed = max(1, -(-request.travellers // int(h["max_guests_per_room"])))
        if int(h["rooms_available"]) < rooms_needed:
            continue
        cutoff_min = _hhmm_min(h["no_show_cutoff"])
        fits_cutoff = est_hotel_min <= cutoff_min
        stay_cost = float(h["nightly_rate_inr"]) * nights * rooms_needed
        candidates.append(
            {
                **h,
                "nights": nights,
                "rooms_needed": rooms_needed,
                "stay_cost_inr": stay_cost,
                "check_in_date": check_in_date,
                "fits_cutoff": fits_cutoff,
            }
        )

    # Prefer hotels that fit no-show cutoff and budget; if over budget, minimize shortfall
    remaining_budget = max(0.0, request.budget_inr - transport_cost_inr)
    candidates.sort(
        key=lambda x: (
            0 if x["fits_cutoff"] else 1,
            0 if x["stay_cost_inr"] <= remaining_budget else 1,
            x["stay_cost_inr"] if x["stay_cost_inr"] > remaining_budget else -float(x.get("rating_synthetic", 4.0)),
            x["stay_cost_inr"],
        )
    )
    selected = candidates[0] if candidates else None
    notes: list[str] = []
    if selected:
        notes.append(
            f"Selected {selected['name']} ({selected['area']}) for {nights} night(s), {selected['rooms_needed']} room(s), check-in {check_in_date} (no-show cutoff {selected['no_show_cutoff']})."
        )
    return {
        "hotel": selected,
        "alternatives": candidates,
        "notes": notes,
    }
