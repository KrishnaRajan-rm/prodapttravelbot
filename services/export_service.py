"""Downloadable simulated trip summary generator."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from config.settings import get_settings
from database.repository import TripRepository


def generate_markdown_summary(trip_id: str, repo: TripRepository, save_to_disk: bool = True) -> tuple[str, Path | None]:
    """Generate a Markdown summary clearly labelled SIMULATION — NOT A REAL BOOKING."""
    trip = repo.get_trip(trip_id)
    ver = repo.get_trip_version(trip_id)
    changes = repo.get_change_history(trip_id)
    if not trip or not ver:
        raise ValueError(f"Trip {trip_id} not found.")

    lines: list[str] = [
        "# SIMULATION — NOT A REAL BOOKING",
        "",
        f"**Trip ID:** `{trip['trip_id']}`  ",
        f"**Title:** {trip['title']}  ",
        f"**Route:** {trip['origin_city']} -> {trip['destination_city']}  ",
        f"**Dates:** {trip['start_date']} to {trip['end_date']}  ",
        f"**Travellers:** {trip['travellers']}  ",
        f"**Status:** `{ver['status'].upper()}` (Version `v{ver['version_number']}`)  ",
        f"**Target Budget:** INR {trip['budget_inr']:,.2f}  ",
        "",
        "> **DISCLAIMER:** SIMULATION — NOT A REAL BOOKING. All transport, hotels, transfers, activities, and prices are synthetic prototype records.",
        "",
        "## Overview",
        ver["itinerary"].get("overview", ""),
        "",
    ]

    if trip.get("assumptions"):
        lines.append("## Assumptions & Missing Information")
        for a in trip["assumptions"]:
            lines.append(f"- Assumption: {a}")
        if trip.get("missing_info"):
            lines.append(f"- Missing fields in original request: {', '.join(trip['missing_info'])}")
        lines.append("")

    if ver["itinerary"].get("preference_decisions"):
        lines.append("## Preference-Driven Decisions")
        for p in ver["itinerary"]["preference_decisions"]:
            lines.append(f"- {p}")
        lines.append("")

    lines.append("## Day-by-Day Itinerary")
    for day in ver["itinerary"].get("days", []):
        lines.append(f"### {day['date']}")
        for item in day.get("items", []):
            st = item["start_time"].split("T", 1)[1][:5] if "T" in item["start_time"] else item["start_time"]
            en = item["end_time"].split("T", 1)[1][:5] if "T" in item["end_time"] else item["end_time"]
            lines.append(
                f"- **{st} - {en}** | `{item['booking_type'].upper()}` | {item['title']} "
                f"(`{item['source_record_id']}`) — INR {float(item['cost_inr']):,.0f} [{item['status']}]"
            )
        lines.append("")

    budget = ver["budget"]
    lines.extend([
        "## Deterministic Budget Breakdown (INR)",
        f"- **Transport:** INR {budget['by_category'].get('transport', 0):,.2f}",
        f"- **Hotel:** INR {budget['by_category'].get('hotel', 0):,.2f}",
        f"- **Transfers:** INR {budget['by_category'].get('transfer', 0):,.2f}",
        f"- **Activities:** INR {budget['by_category'].get('activity', 0):,.2f}",
        f"- **Total Cost:** **INR {budget['total_cost_inr']:,.2f}**",
        f"- **Budget Target:** INR {budget['budget_inr']:,.2f}",
        f"- **Remaining / Shortfall:** INR {budget['remaining_inr']:,.2f} (within_budget={budget['within_budget']})",
        "",
    ])

    if changes:
        lines.append("## Disruption & Change History")
        for chg in changes:
            lines.append(
                f"- **{chg['change_id']}** ({chg['trigger_type']}, status=`{chg['status']}`): "
                f"v{chg['version_before']} -> {('v' + str(chg['version_after'])) if chg['version_after'] else 'unchanged'}"
            )
            for opt in chg.get("options_offered", []):
                if opt.get("option_id") == chg.get("recommended_option_id") or chg.get("customer_decisions"):
                    for citem in opt.get("changes", []):
                        dec = chg.get("customer_decisions", {}).get(citem["change_item_id"], "not_selected")
                        lines.append(f"  - [{dec.upper()}] {citem['summary']}")
        lines.append("")

    lines.append("---")
    lines.append("**SIMULATION — NOT A REAL BOOKING**")
    md = "\n".join(lines)

    saved_path: Path | None = None
    if save_to_disk:
        out_dir = get_settings().exports_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        saved_path = out_dir / f"{trip_id}_v{ver['version_number']}_summary.md"
        saved_path.write_text(md, encoding="utf-8")

    return md, saved_path
