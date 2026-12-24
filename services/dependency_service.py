"""Booking dependency traversal service."""
from __future__ import annotations

from collections import deque
from typing import Any


def find_dependents(root_booking_id: str, bookings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Find all bookings directly or transitively depending on root_booking_id via BFS."""
    by_id = {b["booking_id"]: b for b in bookings}
    children: dict[str, list[str]] = {b["booking_id"]: [] for b in bookings}
    for b in bookings:
        for dep in b.get("depends_on", []):
            if dep in children:
                children[dep].append(b["booking_id"])

    visited: set[str] = {root_booking_id}
    queue: deque[str] = deque([root_booking_id])
    dependents: list[dict[str, Any]] = []

    while queue:
        cur = queue.popleft()
        for nxt in children.get(cur, []):
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
                if nxt in by_id:
                    dependents.append(by_id[nxt])
    return dependents
