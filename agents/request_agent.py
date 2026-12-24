"""Request Understanding Agent: parses plain-English trip requests into structured constraints."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from config.settings import get_settings
from services.data_service import normalize_city
from services.llm_provider import LLMProvider, LLMResponse

KNOWN_CITIES = [
    "New Delhi", "Delhi", "Goa", "Hyderabad", "Chennai",
    "Bengaluru", "Bangalore", "Mumbai", "Jaipur", "Kochi", "Cochin", "Mysuru", "Mysore",
]


class FixedEventSpec(BaseModel):
    title: str
    date: str | None = None
    time: str | None = None
    day_offset: int | None = None


class TripRequest(BaseModel):
    origin_city: str = "Delhi"
    destination_city: str = "Goa"
    start_date: str = "2027-02-05"
    end_date: str = "2027-02-09"
    travellers: int = Field(default=2, ge=1)
    budget_inr: float = Field(default=35000.0, ge=0)
    preferred_modes: list[str] = Field(default_factory=lambda: ["flight", "train", "bus"])
    earliest_departure_time: str | None = None
    return_by_night: bool = False
    preferences: list[str] = Field(default_factory=list)
    fixed_events: list[FixedEventSpec] = Field(default_factory=list)
    mobility_need: str = "moderate"
    assumptions: list[str] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    raw_request: str = ""


def _parse_dates_fallback(text: str) -> tuple[str, str, list[str], list[str]]:
    assumptions: list[str] = []
    missing: list[str] = []
    low = text.lower()

    # Pattern 1: "5-9 Feb 2027" or "5 - 9 February 2027"
    m = re.search(
        r"(\d{1,2})\s*[-–to]+\s*(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s*(\d{4})?",
        low,
    )
    months = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    if m:
        d1, d2, mon_s, yr_s = int(m.group(1)), int(m.group(2)), m.group(3)[:3], m.group(4)
        yr = int(yr_s) if yr_s else 2027
        if not yr_s:
            assumptions.append("Assumed year 2027 for travel dates.")
        mon = months[mon_s]
        return f"{yr:04d}-{mon:02d}-{d1:02d}", f"{yr:04d}-{mon:02d}-{d2:02d}", assumptions, missing

    # Pattern 2: "5 February 2027" with optional "by Sunday night"
    m2 = re.search(
        r"(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s*(\d{4})?",
        low,
    )
    if m2:
        d1, mon_s, yr_s = int(m2.group(1)), m2.group(2)[:3], m2.group(3)
        yr = int(yr_s) if yr_s else 2027
        mon = months[mon_s]
        start_dt = datetime(yr, mon, d1)
        if "sunday" in low:
            # Find next Sunday on or after start_dt
            days_ahead = (6 - start_dt.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 2
            end_dt = start_dt + timedelta(days=days_ahead)
            assumptions.append(f"Mapped 'Sunday' return to {end_dt.strftime('%Y-%m-%d')}.")
        else:
            dur_m = re.search(r"(\d+)\s*(?:day|night)", low)
            days = int(dur_m.group(1)) if dur_m else 3
            end_dt = start_dt + timedelta(days=days)
            assumptions.append(f"Assumed return date {end_dt.strftime('%Y-%m-%d')} ({days} nights).")
        return start_dt.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d"), assumptions, missing

    # ISO dates
    iso_dates = re.findall(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    if len(iso_dates) >= 2:
        return iso_dates[0], iso_dates[1], assumptions, missing
    if len(iso_dates) == 1:
        end_dt = datetime.fromisoformat(iso_dates[0]) + timedelta(days=3)
        assumptions.append(f"Assumed 3-night return on {end_dt.strftime('%Y-%m-%d')}.")
        return iso_dates[0], end_dt.strftime("%Y-%m-%d"), assumptions, missing

    missing.append("travel_dates")
    assumptions.append("Travel dates omitted; defaulted to 2027-02-05 through 2027-02-09.")
    return "2027-02-05", "2027-02-09", assumptions, missing


def _parse_deterministic(raw_request: str) -> TripRequest:
    text = raw_request.strip()
    low = text.lower()
    assumptions: list[str] = []
    missing: list[str] = []

    # Origin -> Destination
    origin, dest = None, None
    route_m = re.search(r"\bfrom\s+([A-Za-z ]+?)\s+to\s+([A-Za-z ]+?)(?:\s+on|\s*,|\s*\.|\s+\d|$)", text, re.I)
    if not route_m:
        route_m = re.search(r"\b([A-Za-z]+)\s+to\s+([A-Za-z]+)\b", text, re.I)
    if route_m:
        cand_o = route_m.group(1).strip()
        cand_d = route_m.group(2).strip()
        for c in KNOWN_CITIES:
            if c.lower() in cand_o.lower():
                origin = normalize_city(c)
            if c.lower() in cand_d.lower():
                dest = normalize_city(c)
    if not origin or not dest:
        found = []
        for c in KNOWN_CITIES:
            idx = low.find(c.lower())
            if idx != -1:
                found.append((idx, normalize_city(c)))
        found.sort(key=lambda x: x[0])
        ordered = []
        for _, city in found:
            if city not in ordered:
                ordered.append(city)
        if len(ordered) >= 2:
            origin, dest = ordered[0], ordered[1]
        elif len(ordered) == 1:
            origin = "Delhi"
            dest = ordered[0]
            assumptions.append("Origin omitted; assumed Delhi.")
            missing.append("origin_city")
        else:
            origin, dest = "Delhi", "Goa"
            assumptions.append("Route omitted; defaulted to Delhi -> Goa.")
            missing.extend(["origin_city", "destination_city"])

    start_date, end_date, d_assump, d_miss = _parse_dates_fallback(text)
    assumptions.extend(d_assump)
    missing.extend(d_miss)

    # Travellers
    travellers = 2
    t_m = re.search(r"\b(one|two|three|four|five|six|\d+)\s+(?:of us|adults?|travellers?|travelers?|people|guests?)\b", low)
    words_num = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
    if t_m:
        tok = t_m.group(1)
        travellers = words_num.get(tok, int(tok) if tok.isdigit() else 2)
    else:
        assumptions.append("Traveller count not explicitly stated; assumed 2 adults.")
        missing.append("travellers")

    # Budget
    budget = 35000.0
    b_m = re.search(r"(?:₹|rs\.?|inr)\s*([\d,]+)", low)
    if b_m:
        budget = float(b_m.group(1).replace(",", ""))
    else:
        assumptions.append("Budget omitted; assumed INR 35,000 total.")
        missing.append("budget_inr")

    # Earliest departure time (e.g. "can't leave before 4 pm")
    earliest_dep = None
    dep_m = re.search(r"(?:not|can't|cannot|after)\s+(?:leave\s+)?(?:before\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", low)
    if dep_m:
        hr = int(dep_m.group(1))
        mn = int(dep_m.group(2) or 0)
        ampm = dep_m.group(3)
        if ampm == "pm" and hr < 12:
            hr += 12
        elif ampm == "am" and hr == 12:
            hr = 0
        earliest_dep = f"{hr:02d}:{mn:02d}"

    # Modes
    modes = []
    if "flight" in low or "fly" in low:
        modes.append("flight")
    if "train" in low or "rail" in low:
        modes.append("train")
    if "bus" in low:
        modes.append("bus")
    if not modes:
        modes = ["flight", "train", "bus"]

    # Preferences
    pref_keywords = [
        "culture", "history", "beach", "beaches", "relaxed", "relaxation",
        "food", "nature", "sunset", "charminar", "morning", "adventure", "garden",
    ]
    prefs = [p for p in pref_keywords if p in low]
    if "beaches" in prefs and "beach" not in prefs:
        prefs.append("beach")
    if "relaxed" in prefs and "relaxation" not in prefs:
        prefs.append("relaxation")

    mobility = "easy" if ("elderly" in low or "wheelchair" in low or "easy mobility" in low) else "moderate"

    # Fixed events
    fixed_events: list[FixedEventSpec] = []
    if "engagement" in low:
        time_m = re.search(r"engagement.*?(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)", low)
        ev_time = "11:00"
        if time_m:
            h, m_val, ap = int(time_m.group(1)), int(time_m.group(2) or 0), time_m.group(3)
            if ap == "pm" and h < 12:
                h += 12
            ev_time = f"{h:02d}:{m_val:02d}"
        start_dt = datetime.fromisoformat(start_date)
        ev_date = (start_dt + timedelta(days=1)).strftime("%Y-%m-%d") if "saturday" in low else start_date
        fixed_events.append(FixedEventSpec(title="Best friend's engagement", date=ev_date, time=ev_time, day_offset=1))

    if "cruise" in low or "sunset cruise" in low:
        c_time = "17:00"
        c_m = re.search(r"(\d{1,2}:\d{2})\s*(?:pm)?\s*(?:sunset\s*)?cruise", low)
        if c_m:
            c_time = c_m.group(1)
        fixed_events.append(FixedEventSpec(title="Dona Paula Sunset Cruise", date=start_date, time=c_time, day_offset=0))

    if "wedding" in low:
        w_m = re.search(r"wedding.*?(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)", low)
        w_time = "10:00"
        if w_m:
            h, m_val, ap = int(w_m.group(1)), int(w_m.group(2) or 0), w_m.group(3)
            if ap == "pm" and h < 12:
                h += 12
            w_time = f"{h:02d}:{m_val:02d}"
        fixed_events.append(FixedEventSpec(title="Wedding ceremony", date=start_date, time=w_time, day_offset=1))

    return TripRequest(
        origin_city=origin,
        destination_city=dest,
        start_date=start_date,
        end_date=end_date,
        travellers=travellers,
        budget_inr=budget,
        preferred_modes=modes,
        earliest_departure_time=earliest_dep,
        return_by_night="sunday night" in low or "night" in low,
        preferences=prefs,
        fixed_events=fixed_events,
        mobility_need=mobility,
        assumptions=assumptions,
        missing_info=missing,
        raw_request=text,
    )


def parse_trip_request(raw_request: str, llm: LLMProvider | None = None) -> tuple[TripRequest, LLMResponse | None]:
    """Parse plain-English trip request using LLM (with prompt-injection guard) and deterministic fallback."""
    det = _parse_deterministic(raw_request)
    provider = llm or LLMProvider()
    prompt_path = get_settings().prompts_dir / "request_prompt.txt"
    sys_prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else "Extract trip JSON."
    user_payload = json.dumps({"untrusted_customer_request": raw_request})
    resp = provider.generate(sys_prompt, user_payload, prompt_version="req-v1.0", json_mode=True)
    if resp.ok:
        try:
            raw_json = resp.text.strip()
            if raw_json.startswith("```"):
                raw_json = raw_json.strip("`").lstrip("json").strip()
            parsed = json.loads(raw_json)
            req = TripRequest(
                origin_city=normalize_city(parsed.get("origin_city") or det.origin_city),
                destination_city=normalize_city(parsed.get("destination_city") or det.destination_city),
                start_date=parsed.get("start_date") or det.start_date,
                end_date=parsed.get("end_date") or det.end_date,
                travellers=int(parsed.get("travellers") or det.travellers),
                budget_inr=float(parsed.get("budget_inr") or det.budget_inr),
                preferred_modes=parsed.get("preferred_modes") or det.preferred_modes,
                earliest_departure_time=parsed.get("earliest_departure_time") or det.earliest_departure_time,
                return_by_night=det.return_by_night,
                preferences=list(dict.fromkeys((parsed.get("preferences") or []) + det.preferences)),
                fixed_events=[FixedEventSpec(**fe) for fe in (parsed.get("fixed_events") or [])] or det.fixed_events,
                mobility_need=parsed.get("mobility_need") or det.mobility_need,
                assumptions=list(dict.fromkeys((parsed.get("assumptions") or []) + det.assumptions)),
                missing_info=list(dict.fromkeys((parsed.get("missing_info") or []) + det.missing_info)),
                raw_request=raw_request,
            )
            return req, resp
        except Exception:
            pass
    return det, resp
