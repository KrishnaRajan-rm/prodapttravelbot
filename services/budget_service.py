"""Deterministic budget calculation service. Never delegates arithmetic to an LLM."""
from __future__ import annotations

from typing import Any


def calculate_budget(
    bookings: list[dict[str, Any]],
    total_budget_inr: float,
    travellers: int,
) -> dict[str, Any]:
    """Compute exact INR line items and totals deterministically."""
    active = [b for b in bookings if b.get("status") not in ("cancelled", "missed", "rejected")]
    by_category: dict[str, float] = {
        "transport": 0.0,
        "hotel": 0.0,
        "transfer": 0.0,
        "activity": 0.0,
        "fixed_event": 0.0,
    }
    line_items: list[dict[str, Any]] = []

    for b in active:
        btype = b.get("booking_type", "activity")
        cost = round(float(b.get("cost_inr", 0.0)), 2)
        if btype in by_category:
            by_category[btype] = round(by_category[btype] + cost, 2)
        line_items.append(
            {
                "booking_id": b["booking_id"],
                "booking_type": btype,
                "title": b.get("title", ""),
                "date": b.get("date", ""),
                "cost_inr": cost,
                "status": b.get("status", "proposed"),
            }
        )

    total_cost = round(sum(item["cost_inr"] for item in line_items), 2)
    remaining = round(float(total_budget_inr) - total_cost, 2)
    within_budget = total_cost <= float(total_budget_inr)
    shortfall = round(max(0.0, total_cost - float(total_budget_inr)), 2)

    return {
        "currency": "INR",
        "travellers": travellers,
        "budget_inr": round(float(total_budget_inr), 2),
        "total_cost_inr": total_cost,
        "remaining_inr": remaining,
        "within_budget": within_budget,
        "shortfall_inr": shortfall,
        "by_category": by_category,
        "line_items": line_items,
        "calculated_by": "deterministic_python",
    }
