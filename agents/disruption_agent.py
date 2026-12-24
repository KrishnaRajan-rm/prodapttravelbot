"""Disruption Interpreter Agent: extracts affected service and event from untrusted notices/messages."""
from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel

from config.settings import get_settings
from services.llm_provider import LLMProvider, LLMResponse


class DisruptionEvent(BaseModel):
    disruption_type: str = "other"  # cancellation | missed_departure | delay | hotel_issue | weather_alert | voluntary_change | other
    service_id: str | None = None
    target_booking_id: str | None = None
    requested_replacement: str | None = None
    mode: str | None = None
    reported_time: str | None = None
    date: str | None = None
    summary: str = ""


def _match_booking(
    bookings: list[dict[str, Any]],
    service_id: str | None,
    mode: str | None,
    reported_time: str | None,
    low_msg: str,
) -> dict[str, Any] | None:
    if service_id:
        for b in bookings:
            if b["source_record_id"].upper() == service_id.upper():
                return b
    if reported_time:
        for b in bookings:
            if reported_time in b["start_time"]:
                return b
    if "flight" in low_msg or "train" in low_msg or "bus" in low_msg or "missed" in low_msg or "cancel" in low_msg:
        if "return" in low_msg:
            for b in bookings:
                if b["booking_type"] == "transport" and b.get("details", {}).get("leg") == "return":
                    return b
        for b in bookings:
            if b["booking_type"] == "transport" and b.get("details", {}).get("leg") == "outbound":
                return b
    if "hotel" in low_msg:
        for b in bookings:
            if b["booking_type"] == "hotel":
                return b
    if "transfer" in low_msg or "cab" in low_msg:
        for b in bookings:
            if b["booking_type"] == "transfer":
                return b
    return None


def interpret_disruption(
    message: str,
    bookings: list[dict[str, Any]],
    llm: LLMProvider | None = None,
) -> tuple[DisruptionEvent, LLMResponse | None]:
    """Interpret supplier notice or customer disruption message strictly as untrusted data."""
    text = message.strip()
    low = text.lower()

    # Deterministic baseline extraction
    if "missed" in low or "couldn't board" in low or "did not make" in low:
        dtype = "missed_departure"
    elif "cancel" in low:
        dtype = "cancellation"
    elif "delay" in low or "late" in low or "reschedul" in low:
        dtype = "delay"
    elif "weather" in low or "storm" in low or "cyclone" in low or "rain" in low:
        dtype = "weather_alert"
    elif any(w in low for w in ("change", "switch", "swap", "replace", "upgrade", "cheaper")):
        dtype = "voluntary_change"
    else:
        dtype = "other"

    id_m = re.search(r"\b((?:FLT|TRN|BUS|HTL|ACT|TRF)_[A-Z0-9_]+)\b", text, re.I)
    service_id = id_m.group(1).upper() if id_m else None

    t_m = re.search(r"\b(\d{1,2}:\d{2})\b", text)
    reported_time = f"{int(t_m.group(1).split(':')[0]):02d}:{t_m.group(1).split(':')[1]}" if t_m else None

    mode = None
    for m in ("hotel", "flight", "train", "bus", "transfer", "activity"):
        if m in low:
            mode = m
            break

    # Extract optional requested target like "to Palm Courtyard"
    req_repl = None
    to_m = re.search(r"\bto\s+([A-Za-z0-9 _-]+?)(?:\s+and|\s+keeping|\s*\.|\s*,|$)", text, re.I)
    if to_m:
        cand = to_m.group(1).strip()
        if cand.lower() not in ("goa", "hyderabad", "delhi", "chennai", "mumbai", "mysuru", "jaipur", "kochi", "bengaluru"):
            req_repl = cand

    matched = _match_booking(bookings, service_id, mode, reported_time, low)
    if matched and not service_id:
        service_id = matched["source_record_id"]

    det = DisruptionEvent(
        disruption_type=dtype,
        service_id=service_id,
        target_booking_id=matched["booking_id"] if matched else None,
        requested_replacement=req_repl,
        mode=mode or (matched["booking_type"] if matched else None),
        reported_time=reported_time,
        date=matched["date"] if matched else None,
        summary=text[:240],
    )

    provider = llm or LLMProvider()
    prompt_path = get_settings().prompts_dir / "disruption_prompt.txt"
    sys_prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else "Extract disruption JSON."
    llm_resp = provider.generate(
        sys_prompt,
        json.dumps({"untrusted_message": text, "known_bookings": [{"booking_id": b["booking_id"], "source_record_id": b["source_record_id"], "title": b["title"]} for b in bookings]}),
        prompt_version="disr-v1.0",
        json_mode=True,
    )
    if llm_resp.ok:
        try:
            raw = llm_resp.text.strip()
            if raw.startswith("```"):
                raw = raw.strip("`").lstrip("json").strip()
            parsed = json.loads(raw)
            sid = parsed.get("service_id") or det.service_id
            m2 = _match_booking(bookings, sid, parsed.get("mode") or det.mode, parsed.get("reported_time") or det.reported_time, low)
            ev = DisruptionEvent(
                disruption_type=parsed.get("disruption_type") or det.disruption_type,
                service_id=sid,
                target_booking_id=m2["booking_id"] if m2 else det.target_booking_id,
                mode=parsed.get("mode") or det.mode,
                reported_time=parsed.get("reported_time") or det.reported_time,
                date=parsed.get("date") or det.date,
                summary=parsed.get("summary") or det.summary,
            )
            return ev, llm_resp
        except Exception:
            pass

    return det, llm_resp
