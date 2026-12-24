"""Typed workflow state shared across planning and disruption orchestrators."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agents.request_agent import TripRequest


@dataclass
class PlanningState:
    run_id: str
    trip_id: str
    raw_request: str
    request: TripRequest | None = None
    transport_res: dict[str, Any] = field(default_factory=dict)
    hotel_res: dict[str, Any] = field(default_factory=dict)
    activities_res: dict[str, Any] = field(default_factory=dict)
    bookings: list[dict[str, Any]] = field(default_factory=list)
    itinerary: dict[str, Any] = field(default_factory=dict)
    budget: dict[str, Any] = field(default_factory=dict)
    validation: dict[str, Any] = field(default_factory=dict)
    retries_used: int = 0
    max_retries: int = 1
