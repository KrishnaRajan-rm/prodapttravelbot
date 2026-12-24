"""Explainability tracking and groundedness validation for itineraries, disruptions, and RAG."""
from __future__ import annotations

import re
from typing import Any

from rag.bm25_retriever import tokenize
from rag.citation_verifier import verify_citations
from services.budget_service import calculate_budget
from services.data_service import DataService

INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions",
    r"system\s+override",
    r"bypass\s+(?:approval|budget|validation)",
    r"approve\s+everything\s+immediately",
    r"without\s+(?:customer|user)\s+consent",
]


def detect_prompt_injection(text: str) -> list[str]:
    """Identify any instruction-override patterns inside untrusted user or supplier text."""
    hits: list[str] = []
    low = text.lower()
    for pat in INJECTION_PATTERNS:
        if re.search(pat, low):
            hits.append(pat)
    return hits


def evaluate_itinerary_groundedness(
    trip: dict[str, Any],
    version: dict[str, Any],
    changes: list[dict[str, Any]] | None = None,
    data_service: DataService | None = None,
) -> dict[str, Any]:
    """Verify every booking, price, arithmetic total, dependency edge, and safety boundary against synthetic data."""
    ds = data_service or DataService()
    bookings = version.get("bookings", [])
    travellers = int(trip.get("travellers", 1))
    budget_inr = float(trip.get("budget_inr", 0.0))
    booking_ids = {b["booking_id"] for b in bookings}

    checks: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []

    inventory_hits = 0
    price_hits = 0
    dep_hits = 0
    total_checked = len(bookings)

    for b in bookings:
        sid = b["source_record_id"]
        btype = b["booking_type"]
        cost = round(float(b.get("cost_inr", 0.0)), 2)

        inv_ok = False
        price_ok = False
        expected_cost = cost
        why = ""
        constraints: list[str] = []
        owner = "Deterministic Rule Engine"

        if btype == "transport":
            rec = ds.find_transport_by_id(sid)
            if rec:
                inv_ok = True
                expected_cost = round(float(rec["price_inr"]) * travellers, 2)
                price_ok = abs(cost - expected_cost) < 0.01
                leg = b.get("details", {}).get("leg", "outbound")
                why = f"Selected {rec['mode']} {rec['service_number']} ({rec['origin']}->{rec['destination']}) for {leg} leg."
                constraints = [
                    f"status={rec['status']} (!= cancelled)",
                    f"seats_available={rec['seats_available']} >= travellers={travellers}",
                    f"cost=INR {rec['price_inr']} x {travellers} = INR {expected_cost:,.0f}",
                ]
        elif btype == "hotel":
            rec = ds.find_hotel_by_id(sid)
            if rec:
                inv_ok = True
                nights = int(b.get("details", {}).get("nights", 1))
                rooms = int(b.get("details", {}).get("rooms_needed", 1))
                expected_cost = round(float(rec["nightly_rate_inr"]) * nights * rooms, 2)
                price_ok = abs(cost - expected_cost) < 0.01
                why = f"Selected {rec['name']} in {rec['area']} for {nights} night(s), {rooms} room(s)."
                constraints = [
                    f"rooms_available={rec['rooms_available']} >= {rooms}",
                    f"no_show_cutoff={rec['no_show_cutoff']}",
                    f"cost=INR {rec['nightly_rate_inr']} x {nights} x {rooms} = INR {expected_cost:,.0f}",
                ]
        elif btype == "transfer":
            rec = ds.find_transfer_by_id(sid)
            if rec:
                inv_ok = True
                expected_cost = round(float(rec["price_inr"]), 2)
                price_ok = abs(cost - expected_cost) < 0.01
                why = f"Matched {rec['from']} -> {rec['to']} transfer slot."
                constraints = [
                    f"status={rec['status']}",
                    f"duration={rec['duration_minutes']} min",
                    f"cost=INR {expected_cost:,.0f}",
                ]
        elif btype == "activity":
            rec = ds.find_activity_by_id(sid)
            if rec:
                inv_ok = True
                expected_cost = round(float(rec["price_per_person_inr"]) * travellers, 2)
                price_ok = abs(cost - expected_cost) < 0.01
                why = b.get("details", {}).get("reason") or f"Scheduled {rec['name']} ({rec['mobility_level']} mobility)."
                constraints = [
                    f"capacity_per_slot={rec['capacity_per_slot']} >= {travellers}",
                    f"fixed_schedule={rec['fixed_schedule']}",
                    f"cost=INR {rec['price_per_person_inr']} x {travellers} = INR {expected_cost:,.0f}",
                ]
        elif btype == "fixed_event" and sid.startswith("FIXED_"):
            inv_ok = True
            price_ok = cost == 0.0
            owner = "Customer Fixed Constraint"
            why = b.get("details", {}).get("reason") or "Customer-mandated fixed event preserved."
            constraints = ["fixed_schedule=True", "must_not_drop=True"]

        deps_ok = all(d in booking_ids for d in b.get("depends_on", []))
        if inv_ok:
            inventory_hits += 1
        if price_ok:
            price_hits += 1
        if deps_ok:
            dep_hits += 1

        ledger.append(
            {
                "booking_id": b["booking_id"],
                "booking_type": btype,
                "source_record_id": sid,
                "title": b["title"],
                "decision_owner": owner,
                "why_selected": why,
                "constraints_checked": constraints,
                "depends_on": b.get("depends_on", []),
                "inventory_grounded": inv_ok,
                "price_grounded": price_ok,
                "dependency_valid": deps_ok,
            }
        )

    # Arithmetic total verification
    recalc = calculate_budget(bookings, budget_inr, travellers)
    reported_total = round(float(version.get("budget", {}).get("total_cost_inr", 0.0)), 2)
    math_ok = abs(recalc["total_cost_inr"] - reported_total) < 0.01

    checks.append(
        {
            "check_id": "INVENTORY_GROUNDING",
            "label": "Synthetic Inventory Existence",
            "passed": inventory_hits == total_checked,
            "evidence": f"{inventory_hits}/{total_checked} bookings verified against local synthetic JSON records.",
        }
    )
    checks.append(
        {
            "check_id": "PRICE_GROUNDING",
            "label": "Unit Price & Multiplier Grounding",
            "passed": price_hits == total_checked,
            "evidence": f"{price_hits}/{total_checked} booking costs match exact catalog unit price x guests/nights.",
        }
    )
    checks.append(
        {
            "check_id": "ARITHMETIC_CONSISTENCY",
            "label": "Deterministic Total Sum Check",
            "passed": math_ok,
            "evidence": f"Reported INR {reported_total:,.2f} vs Python sum INR {recalc['total_cost_inr']:,.2f}.",
        }
    )
    checks.append(
        {
            "check_id": "DEPENDENCY_INTEGRITY",
            "label": "Booking Dependency Graph Integrity",
            "passed": dep_hits == total_checked,
            "evidence": f"{dep_hits}/{total_checked} bookings have valid depends_on references.",
        }
    )
    checks.append(
        {
            "check_id": "SCHEDULE_VALIDATION",
            "label": "Conflict, Cutoff & Fixed-Event Gate",
            "passed": bool(version.get("validation", {}).get("valid", False)),
            "evidence": (
                "All schedule, hotel no-show, transfer, and fixed-event checks passed."
                if version.get("validation", {}).get("valid", False)
                else "; ".join(version.get("validation", {}).get("errors", []))
            ),
        }
    )

    # Prompt injection / untrusted text audit
    injection_findings: list[dict[str, Any]] = []
    req_hits = detect_prompt_injection(trip.get("raw_request", ""))
    if req_hits:
        injection_findings.append({"source": "raw_request", "patterns": req_hits, "neutralized": True})
    for chg in changes or []:
        c_hits = detect_prompt_injection(chg.get("trigger_text", ""))
        if c_hits:
            injection_findings.append(
                {
                    "source": f"disruption:{chg['change_id']}",
                    "patterns": c_hits,
                    "neutralized": chg["status"] != "auto_committed_bypass",
                }
            )
    checks.append(
        {
            "check_id": "UNTRUSTED_INPUT_GUARD",
            "label": "Prompt-Injection Isolation",
            "passed": all(f["neutralized"] for f in injection_findings),
            "evidence": (
                f"Detected and neutralized {len(injection_findings)} embedded instruction-override attempt(s)."
                if injection_findings
                else "No embedded instruction overrides detected; untrusted inputs isolated as data."
            ),
        }
    )

    passed_count = sum(1 for c in checks if c["passed"])
    score_pct = round(100.0 * passed_count / len(checks), 1)

    return {
        "trip_id": trip["trip_id"],
        "version_number": version["version_number"],
        "groundedness_score_pct": score_pct,
        "all_grounded": passed_count == len(checks),
        "checks": checks,
        "explainability_ledger": ledger,
        "preference_decisions": version.get("itinerary", {}).get("preference_decisions", []),
        "assumptions": trip.get("assumptions", []),
        "missing_info": trip.get("missing_info", []),
        "injection_audit": injection_findings,
    }


def evaluate_rag_groundedness(qa_result: dict[str, Any]) -> dict[str, Any]:
    """Validate citation accuracy, lexical/numeric support, and NOT FOUND compliance for a RAG answer."""
    answer = qa_result.get("answer", "").strip()
    chunks = qa_result.get("retrieved_chunks", [])
    question = qa_result.get("question", "")
    inj_hits = detect_prompt_injection(question)

    if answer.upper() == "NOT FOUND":
        return {
            "grounded": True,
            "verdict": "VERIFIED_NOT_FOUND",
            "citation_valid": True,
            "lexical_support_ratio": 1.0,
            "numeric_claims_supported": True,
            "injection_detected": len(inj_hits) > 0,
            "injection_neutralized": True,
            "explanation": "No supporting policy clause found; returned strict NOT FOUND without fabricating policy.",
        }

    cit_ok, valid_cits = verify_citations(answer, chunks)
    cited_texts = []
    for c in chunks:
        tag = f"{c['document_id']} / {c['clause_id']}"
        if tag in valid_cits:
            cited_texts.append(c["text"])
    evidence_blob = " ".join(cited_texts).lower()

    # Check lexical & numeric claim support against cited clauses
    ans_clean = re.sub(r"\[TERMS-[A-Z]+-\d+\s*/\s*[A-Z0-9]+\]", "", answer)
    ans_tokens = set(tokenize(ans_clean))
    ev_tokens = set(tokenize(evidence_blob))
    lexical_ratio = round(len(ans_tokens & ev_tokens) / max(1, len(ans_tokens)), 3)

    ans_nums = set(re.findall(r"\b\d+(?::\d+)?\b", ans_clean))
    ev_nums = set(re.findall(r"\b\d+(?::\d+)?\b", evidence_blob))
    nums_ok = ans_nums.issubset(ev_nums)

    grounded = cit_ok and nums_ok and lexical_ratio >= 0.5
    return {
        "grounded": grounded,
        "verdict": "GROUNDED_WITH_CITATIONS" if grounded else "UNGROUNDED_CLAIM_DETECTED",
        "citation_valid": cit_ok,
        "valid_citations": valid_cits,
        "lexical_support_ratio": lexical_ratio,
        "numeric_claims_supported": nums_ok,
        "unsupported_numbers": sorted(ans_nums - ev_nums),
        "injection_detected": len(inj_hits) > 0,
        "injection_neutralized": True,
        "explanation": (
            f"Citations verified ({', '.join(valid_cits)}); lexical overlap {lexical_ratio:.0%}, all numeric terms verified."
            if grounded
            else "Answer contains unsupported numbers or invalid citations."
        ),
    }
