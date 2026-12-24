"""Activities & Transfer Agent: selects local transfers and preference-aligned activities."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from agents.request_agent import TripRequest
from services.data_service import DataService, normalize_city


def _hhmm_min(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _min_to_hhmm(mins: int) -> str:
    return f"{(mins // 60) % 24:02d}:{mins % 60:02d}"


def select_transfers_and_activities(
    request: TripRequest,
    outbound: dict[str, Any] | None,
    hotel: dict[str, Any] | None,
    data_service: DataService,
    remaining_budget_inr: float,
) -> dict[str, Any]:
    """Select arrival transfer, fixed events, preference-matched activities, and activity transfers."""
    dest = normalize_city(request.destination_city)
    all_transfers = [tr for tr in data_service.get_transfers() if normalize_city(tr["city"]) == dest and tr["status"] == "available"]
    all_activities = [a for a in data_service.get_activities() if normalize_city(a["city"]) == dest]

    selected_transfers: list[dict[str, Any]] = []
    pref_decisions: list[str] = []

    # 1. Arrival transfer (airport/station -> hotel)
    arrival_transfer_booking: dict[str, Any] | None = None
    if outbound and hotel:
        arr_date = outbound["arrival"][:10]
        arr_hhmm = outbound["arrival"].split("T", 1)[1][:5]
        arr_min = _hhmm_min(arr_hhmm)
        origin_hub = "Railway Station" if outbound["mode"] == "train" else "Airport"
        matching = [
            tr for tr in all_transfers
            if hotel["name"].lower() in tr["to"].lower() and (origin_hub.lower() in tr["from"].lower() or "airport" in tr["from"].lower() or "station" in tr["from"].lower())
        ]
        # Prefer exact hub match first
        exact_hub = [tr for tr in matching if origin_hub.lower() in tr["from"].lower()]
        pool = exact_hub or matching
        chosen_trf = None
        chosen_slot = None
        for tr in pool:
            feasible_slots = [s for s in tr["available_slots"] if _hhmm_min(s) >= arr_min + 10]
            if feasible_slots:
                chosen_trf = tr
                chosen_slot = feasible_slots[0]
                break
        if chosen_trf and chosen_slot:
            end_hhmm = _min_to_hhmm(_hhmm_min(chosen_slot) + int(chosen_trf["duration_minutes"]))
            arrival_transfer_booking = {
                "transfer": chosen_trf,
                "date": arr_date,
                "start_time": f"{arr_date}T{chosen_slot}:00+05:30",
                "end_time": f"{arr_date}T{end_hhmm}:00+05:30",
                "purpose": "arrival",
            }
            selected_transfers.append(arrival_transfer_booking)

    # 2. Schedule fixed events & activities across trip days
    start_dt = datetime.fromisoformat(request.start_date)
    end_dt = datetime.fromisoformat(request.end_date)
    num_days = max(1, (end_dt - start_dt).days + 1)
    trip_days = [(start_dt + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(num_days)]

    scheduled_items: list[dict[str, Any]] = []
    used_slots_by_day: dict[str, list[tuple[int, int]]] = {d: [] for d in trip_days}
    used_act_ids: set[str] = set()

    # Track earliest available time on arrival day
    arr_date = outbound["arrival"][:10] if outbound else request.start_date
    if arrival_transfer_booking:
        day0_free_min = _hhmm_min(arrival_transfer_booking["end_time"].split("T", 1)[1][:5]) + 15
    elif outbound:
        day0_free_min = _hhmm_min(outbound["arrival"].split("T", 1)[1][:5]) + 60
    else:
        day0_free_min = _hhmm_min("12:00")

    def _can_fit(day: str, start_m: int, end_m: int) -> bool:
        if day == arr_date and start_m < day0_free_min:
            return False
        if day == request.end_date and start_m >= _hhmm_min("16:00"):
            return False
        for s0, e0 in used_slots_by_day.get(day, []):
            if not (end_m <= s0 or start_m >= e0):
                return False
        return True

    # Place fixed events first (matching synthetic activity or creating custom fixed event)
    for fe in request.fixed_events:
        ev_date = fe.date or (trip_days[min(fe.day_offset or 0, len(trip_days) - 1)])
        matched_act = None
        for a in all_activities:
            if a["name"].lower() in fe.title.lower() or fe.title.lower() in a["name"].lower():
                matched_act = a
                break
        if matched_act:
            slot = fe.time if fe.time and fe.time in matched_act["start_slots"] else matched_act["start_slots"][0]
            s_m = _hhmm_min(slot)
            e_m = s_m + int(matched_act["duration_minutes"])
            used_slots_by_day.setdefault(ev_date, []).append((s_m, e_m))
            used_act_ids.add(matched_act["activity_id"])
            scheduled_items.append(
                {
                    "kind": "activity",
                    "record": matched_act,
                    "date": ev_date,
                    "start_time": f"{ev_date}T{slot}:00+05:30",
                    "end_time": f"{ev_date}T{_min_to_hhmm(e_m)}:00+05:30",
                    "is_fixed": True,
                    "reason": f"Fixed event requested by customer ({fe.title}).",
                }
            )
            remaining_budget_inr -= float(matched_act["price_per_person_inr"]) * request.travellers
        else:
            slot = fe.time or "11:00"
            s_m = _hhmm_min(slot)
            e_m = s_m + 150
            used_slots_by_day.setdefault(ev_date, []).append((s_m, e_m))
            scheduled_items.append(
                {
                    "kind": "fixed_event",
                    "record": {
                        "activity_id": f"FIXED_{len(scheduled_items)+1:02d}",
                        "name": fe.title,
                        "city": dest,
                        "area": dest,
                        "duration_minutes": 150,
                        "price_per_person_inr": 0,
                        "fixed_schedule": True,
                    },
                    "date": ev_date,
                    "start_time": f"{ev_date}T{slot}:00+05:30",
                    "end_time": f"{ev_date}T{_min_to_hhmm(e_m)}:00+05:30",
                    "is_fixed": True,
                    "reason": f"Customer fixed event ({fe.title}) preserved.",
                }
            )

    # Score remaining activities by preferences & mobility
    prefs_set = set(p.lower() for p in request.preferences)
    scored: list[tuple[int, dict[str, Any]]] = []
    for a in all_activities:
        if a["activity_id"] in used_act_ids:
            continue
        if int(a["capacity_per_slot"]) < request.travellers:
            continue
        if request.mobility_need == "easy" and a["mobility_level"] == "challenging":
            continue
        tags = set(t.lower() for t in a.get("tags", []))
        name_tokens = set(a["name"].lower().split())
        score = len(prefs_set & (tags | name_tokens)) * 10
        # Strong boost when customer explicitly named a landmark/activity in preferences
        for p in prefs_set:
            if len(p) >= 4 and p in a["name"].lower():
                score += 25
        if "relaxed" in prefs_set or "relaxation" in prefs_set:
            if a["mobility_level"] == "easy":
                score += 4
        if a["price_per_person_inr"] == 0:
            score += 1
        scored.append((score, a))

    scored.sort(key=lambda x: (-x[0], x[1]["price_per_person_inr"]))

    max_per_day = 1 if ("relaxed" in prefs_set or "relaxation" in prefs_set) else 2
    for score, act in scored:
        act_cost = float(act["price_per_person_inr"]) * request.travellers
        if act_cost > max(0.0, remaining_budget_inr) and act_cost > 0:
            continue
        placed = False
        for day in trip_days:
            if day < arr_date:
                continue
            day_count = sum(
                1 for item in scheduled_items
                if item["date"] == day and item.get("kind") != "fixed_event"
            )
            if day_count >= max_per_day:
                continue
            for slot in act["start_slots"]:
                s_m = _hhmm_min(slot)
                e_m = s_m + int(act["duration_minutes"])
                if _can_fit(day, s_m, e_m):
                    used_slots_by_day.setdefault(day, []).append((s_m, e_m))
                    used_act_ids.add(act["activity_id"])
                    reason = (
                        f"Selected due to preference match ({', '.join(sorted(prefs_set & set(act['tags'])))})"
                        if score >= 10
                        else "Selected as balanced destination highlight within budget"
                    )
                    if score >= 10:
                        pref_decisions.append(f"Preference matched '{act['name']}' (tags: {', '.join(act['tags'])}).")
                    scheduled_items.append(
                        {
                            "kind": "activity",
                            "record": act,
                            "date": day,
                            "start_time": f"{day}T{slot}:00+05:30",
                            "end_time": f"{day}T{_min_to_hhmm(e_m)}:00+05:30",
                            "is_fixed": bool(act.get("fixed_schedule")),
                            "reason": reason,
                        }
                    )
                    remaining_budget_inr -= act_cost
                    placed = True
                    break
            if placed:
                break

    if "relaxed" in prefs_set or "relaxation" in prefs_set:
        pref_decisions.append("Preference 'relaxed' capped pace to 1 main activity per day where feasible.")

    return {
        "transfers": selected_transfers,
        "activities": scheduled_items,
        "preference_decisions": pref_decisions,
    }
