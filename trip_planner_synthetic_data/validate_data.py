"""Validate synthetic data files against 05_synthetic_data_spec.md."""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


DATA_DIR = Path(__file__).resolve().parent


def _parse_iso(ts: str) -> datetime:
    if "+05:30" not in ts:
        raise ValueError(f"Timestamp missing +05:30 offset: {ts}")
    return datetime.fromisoformat(ts)


def _check_unique(records: list[dict[str, Any]], key: str, label: str, errors: list[str]) -> None:
    seen: set[str] = set()
    for idx, rec in enumerate(records):
        val = rec.get(key)
        if not val or not isinstance(val, str):
            errors.append(f"{label}[{idx}] missing string {key}")
            continue
        if val in seen:
            errors.append(f"{label} duplicate {key}: {val}")
        seen.add(val)


def validate_all() -> tuple[bool, list[str], dict[str, int]]:
    errors: list[str] = []
    counts: dict[str, int] = {}

    # 1. Transport
    t_path = DATA_DIR / "transport.json"
    t_data = json.loads(t_path.read_text(encoding="utf-8"))
    t_recs = t_data.get("records", [])
    _check_unique(t_recs, "transport_id", "transport", errors)
    modes = {"flight": 0, "train": 0, "bus": 0}
    has_cancelled = False
    for r in t_recs:
        mode = r.get("mode")
        if mode in modes:
            modes[mode] += 1
        else:
            errors.append(f"transport {r.get('transport_id')} invalid mode: {mode}")
        try:
            dep = _parse_iso(r["departure"])
            arr = _parse_iso(r["arrival"])
            if arr <= dep:
                errors.append(f"transport {r['transport_id']} arrival <= departure")
            diff_min = int((arr - dep).total_seconds() // 60)
            if abs(diff_min - int(r["duration_minutes"])) > 5:
                errors.append(
                    f"transport {r['transport_id']} duration mismatch: {r['duration_minutes']} vs {diff_min}"
                )
        except Exception as exc:
            errors.append(f"transport {r.get('transport_id')} timestamp error: {exc}")
        if r.get("price_inr", -1) < 0 or r.get("seats_available", -1) < 0:
            errors.append(f"transport {r.get('transport_id')} negative price or seats")
        if r.get("status") == "cancelled":
            has_cancelled = True

    counts["flights"] = modes["flight"]
    counts["trains"] = modes["train"]
    counts["buses"] = modes["bus"]
    if modes["flight"] < 10:
        errors.append(f"Need >= 10 flights, got {modes['flight']}")
    if modes["train"] < 5:
        errors.append(f"Need >= 5 trains, got {modes['train']}")
    if modes["bus"] < 5:
        errors.append(f"Need >= 5 buses, got {modes['bus']}")
    if not has_cancelled:
        errors.append("Need at least one cancelled transport service")

    # 2. Hotels
    h_data = json.loads((DATA_DIR / "hotels.json").read_text(encoding="utf-8"))
    h_recs = h_data.get("records", [])
    _check_unique(h_recs, "hotel_id", "hotels", errors)
    counts["hotels"] = len(h_recs)
    if len(h_recs) < 12:
        errors.append(f"Need >= 12 hotels, got {len(h_recs)}")
    for r in h_recs:
        for field in ("hotel_id", "name", "city", "area", "check_in", "check_out", "late_checkin_until", "no_show_cutoff"):
            if not r.get(field):
                errors.append(f"hotel {r.get('hotel_id')} missing {field}")
        if r.get("nightly_rate_inr", -1) < 0 or r.get("rooms_available", -1) < 0 or r.get("max_guests_per_room", 0) <= 0:
            errors.append(f"hotel {r.get('hotel_id')} invalid rate/rooms/capacity")

    # 3. Activities
    a_data = json.loads((DATA_DIR / "activities.json").read_text(encoding="utf-8"))
    a_recs = a_data.get("records", [])
    _check_unique(a_recs, "activity_id", "activities", errors)
    counts["activities"] = len(a_recs)
    if len(a_recs) < 20:
        errors.append(f"Need >= 20 activities, got {len(a_recs)}")
    for r in a_recs:
        if r.get("price_per_person_inr", -1) < 0 or r.get("capacity_per_slot", 0) <= 0 or r.get("duration_minutes", 0) <= 0:
            errors.append(f"activity {r.get('activity_id')} invalid price/capacity/duration")
        if r.get("mobility_level") not in ("easy", "moderate", "challenging"):
            errors.append(f"activity {r.get('activity_id')} invalid mobility_level")

    # 4. Transfers
    tr_data = json.loads((DATA_DIR / "transfers.json").read_text(encoding="utf-8"))
    tr_recs = tr_data.get("records", [])
    _check_unique(tr_recs, "transfer_id", "transfers", errors)
    counts["transfers"] = len(tr_recs)
    if len(tr_recs) < 12:
        errors.append(f"Need >= 12 transfers, got {len(tr_recs)}")
    if not any(r.get("status") == "unavailable" for r in tr_recs):
        errors.append("Need at least one unavailable transfer option")
    for r in tr_recs:
        if r.get("price_inr", -1) < 0 or r.get("duration_minutes", 0) <= 0:
            errors.append(f"transfer {r.get('transfer_id')} invalid price/duration")

    # 5. Test cases
    tc_data = json.loads((DATA_DIR / "test_cases.json").read_text(encoding="utf-8"))
    tc_cases = tc_data.get("cases", [])
    _check_unique(tc_cases, "test_id", "test_cases", errors)
    counts["test_cases"] = len(tc_cases)
    if len(tc_cases) < 8:
        errors.append(f"Need >= 8 test cases, got {len(tc_cases)}")

    # 6. Supplier terms
    terms_dir = DATA_DIR / "supplier_terms"
    for fname in ("airline_terms.txt", "hotel_terms.txt", "activity_terms.txt"):
        fpath = terms_dir / fname
        if not fpath.exists():
            errors.append(f"Missing supplier document: {fname}")
            continue
        text = fpath.read_text(encoding="utf-8")
        if "synthetic" not in text.lower() and "fictional" not in text.lower():
            errors.append(f"{fname} missing synthetic/fictional notice")
        clause_count = sum(1 for line in text.splitlines() if line.strip().startswith("CLAUSE "))
        counts[fname] = clause_count
        if clause_count < 5:
            errors.append(f"{fname} needs >= 5 clauses, got {clause_count}")

    return len(errors) == 0, errors, counts


if __name__ == "__main__":
    ok, errs, stats = validate_all()
    print("Synthetic Data Counts:", json.dumps(stats, indent=2))
    if ok:
        print("VALIDATION RESULT: PASS")
        sys.exit(0)
    print("VALIDATION RESULT: FAIL")
    for e in errs:
        print(f"  - {e}")
    sys.exit(1)
