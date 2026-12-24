"""History manager for inspecting trip versions, diffs, and customer decisions."""
from __future__ import annotations

from typing import Any

from database.repository import TripRepository


def get_full_history(trip_id: str, repo: TripRepository) -> dict[str, Any]:
    """Return trip metadata, all saved versions, change proposals, and approvals."""
    trip = repo.get_trip(trip_id)
    versions = repo.list_trip_versions(trip_id)
    changes = repo.get_change_history(trip_id)
    approvals = repo.get_approvals(trip_id)
    traces = repo.get_traces(trip_id=trip_id)
    return {
        "trip": trip,
        "versions": versions,
        "changes": changes,
        "approvals": approvals,
        "traces": traces,
    }
