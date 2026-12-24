"""Explicit state-graph orchestrator for initial trip planning with validation & retry."""
from __future__ import annotations

import uuid
from typing import Any

from agents.activities_agent import select_transfers_and_activities
from agents.hotel_agent import select_hotel
from agents.itinerary_agent import build_bookings_and_itinerary
from agents.request_agent import parse_trip_request
from agents.transport_agent import select_transport
from audit.trace_manager import TraceManager
from database.repository import TripRepository
from orchestration.state import PlanningState
from services.data_service import DataService
from services.llm_provider import LLMProvider
from services.validation_service import validate_itinerary


def run_planning_workflow(
    raw_request: str,
    repo: TripRepository,
    data_service: DataService | None = None,
    llm: LLMProvider | None = None,
    use_llm_narration: bool = False,
) -> dict[str, Any]:
    """Execute multi-agent planning pipeline and persist proposed v1 in SQLite."""
    ds = data_service or DataService()
    llm_client = llm or LLMProvider()
    tracer = TraceManager(repo)
    run_id = tracer.new_run_id("PLAN")
    trip_id = f"TRIP_{uuid.uuid4().hex[:8].upper()}"
    state = PlanningState(run_id=run_id, trip_id=trip_id, raw_request=raw_request)

    # Step 1: Request Understanding
    with tracer.trace_step(run_id, "planning", "request_understanding", trip_id=trip_id) as tctx:
        req, req_llm = parse_trip_request(raw_request, llm=llm_client)
        state.request = req
        tctx["metadata"] = {
            "route": f"{req.origin_city}->{req.destination_city}",
            "dates": f"{req.start_date}..{req.end_date}",
            "travellers": req.travellers,
        }
    if req_llm:
        tracer.record_llm_attempts(run_id, "planning", "request_understanding", req_llm, trip_id=trip_id)

    assert state.request is not None
    req = state.request

    # Persist trip header first
    repo.create_trip(
        trip_id=trip_id,
        title=f"{req.origin_city} to {req.destination_city} ({req.start_date})",
        origin_city=req.origin_city,
        destination_city=req.destination_city,
        start_date=req.start_date,
        end_date=req.end_date,
        travellers=req.travellers,
        budget_inr=req.budget_inr,
        raw_request=raw_request,
        assumptions=req.assumptions,
        missing_info=req.missing_info,
        preferences={
            "preferred_modes": req.preferred_modes,
            "preferences": req.preferences,
            "mobility_need": req.mobility_need,
            "earliest_departure_time": req.earliest_departure_time or "",
            "fixed_events": [fe.model_dump() for fe in req.fixed_events],
        },
        status="proposed",
    )

    # Step 2: Transport Agent
    with tracer.trace_step(run_id, "planning", "transport_planner", trip_id=trip_id) as tctx:
        state.transport_res = select_transport(req, ds)
        tctx["metadata"] = {
            "outbound": state.transport_res["outbound"]["transport_id"] if state.transport_res.get("outbound") else None,
            "return": state.transport_res["return"]["transport_id"] if state.transport_res.get("return") else None,
        }

    # Step 3: Hotel Agent
    with tracer.trace_step(run_id, "planning", "hotel_planner", trip_id=trip_id) as tctx:
        t_cost = 0.0
        for leg in ("outbound", "return"):
            if state.transport_res.get(leg):
                t_cost += float(state.transport_res[leg]["price_inr"]) * req.travellers
        state.hotel_res = select_hotel(req, state.transport_res.get("outbound"), ds, transport_cost_inr=t_cost)
        tctx["metadata"] = {
            "hotel": state.hotel_res["hotel"]["hotel_id"] if state.hotel_res.get("hotel") else None,
        }

    # Step 4: Activities & Transfers Agent
    with tracer.trace_step(run_id, "planning", "activities_and_transfers_planner", trip_id=trip_id) as tctx:
        h_cost = float(state.hotel_res["hotel"]["stay_cost_inr"]) if state.hotel_res.get("hotel") else 0.0
        rem_budget = req.budget_inr - t_cost - h_cost
        state.activities_res = select_transfers_and_activities(
            req,
            state.transport_res.get("outbound"),
            state.hotel_res.get("hotel"),
            ds,
            remaining_budget_inr=rem_budget,
        )
        tctx["metadata"] = {
            "transfers": len(state.activities_res.get("transfers", [])),
            "activities": len(state.activities_res.get("activities", [])),
        }

    # Step 5: Itinerary & Budget Builder
    with tracer.trace_step(run_id, "planning", "itinerary_and_budget_builder", trip_id=trip_id) as tctx:
        bookings, itinerary, budget, itin_llm = build_bookings_and_itinerary(
            req,
            state.transport_res,
            state.hotel_res,
            state.activities_res,
            llm=llm_client if use_llm_narration else None,
        )
        state.bookings = bookings
        state.itinerary = itinerary
        state.budget = budget
        tctx["metadata"] = {"total_cost_inr": budget["total_cost_inr"]}
    if itin_llm:
        tracer.record_llm_attempts(run_id, "planning", "itinerary_narration", itin_llm, trip_id=trip_id)

    # Step 6: Review & Validation (with bounded retry if hotel/transfer conflict can be fixed)
    trip_meta = {
        "travellers": req.travellers,
        "budget_inr": req.budget_inr,
        "mobility_need": req.mobility_need,
        "start_date": req.start_date,
        "earliest_departure_time": req.earliest_departure_time,
        "fixed_events": [fe.model_dump() for fe in req.fixed_events],
    }
    with tracer.trace_step(run_id, "planning", "review_and_validation", trip_id=trip_id) as tctx:
        validation = validate_itinerary(state.bookings, trip_meta, ds)
        state.validation = validation
        tctx["metadata"] = {"valid": validation["valid"], "errors": validation["errors"]}

    # If invalid due to hotel cutoff and another hotel fits, retry hotel selection once
    if not state.validation["valid"] and state.retries_used < state.max_retries:
        if any("no-show cutoff" in e.lower() for e in state.validation["errors"]):
            state.retries_used += 1
            with tracer.trace_step(run_id, "planning", "retry_hotel_for_cutoff", trip_id=trip_id):
                alts = [h for h in state.hotel_res.get("alternatives", []) if h.get("fits_cutoff")]
                if alts:
                    state.hotel_res["hotel"] = alts[0]
                    bookings, itinerary, budget, _ = build_bookings_and_itinerary(
                        req, state.transport_res, state.hotel_res, state.activities_res, llm=None
                    )
                    state.bookings = bookings
                    state.itinerary = itinerary
                    state.budget = budget
                    state.validation = validate_itinerary(state.bookings, trip_meta, ds)

    # Persist Version 1 as 'proposed' (requires explicit customer approval to become 'approved')
    ver_num = repo.get_next_version_number(trip_id)
    repo.save_version(
        trip_id=trip_id,
        version_number=ver_num,
        status="proposed",
        itinerary=state.itinerary,
        budget=state.budget,
        validation=state.validation,
        bookings=state.bookings,
        notes="Initial proposed itinerary awaiting customer approval.",
        make_current=True,
    )

    return {
        "trip_id": trip_id,
        "run_id": run_id,
        "version_number": ver_num,
        "status": "proposed",
        "request": req.model_dump(),
        "bookings": state.bookings,
        "itinerary": state.itinerary,
        "budget": state.budget,
        "validation": state.validation,
    }
