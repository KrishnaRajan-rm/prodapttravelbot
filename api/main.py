"""FastAPI server exposing planning, disruption, approval, RAG, explainability, and trace endpoints."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audit.approval_manager import apply_customer_decisions, approve_initial_trip
from audit.explainability_service import evaluate_itinerary_groundedness, evaluate_rag_groundedness
from audit.history_manager import get_full_history
from audit.trace_manager import TraceManager
from config.settings import get_settings
from database.repository import TripRepository
from orchestration.disruption_graph import run_disruption_workflow
from orchestration.planning_graph import run_planning_workflow
from rag.answer_generator import answer_supplier_question
from rag.benchmark import run_retrieval_benchmark
from rag.bm25_retriever import BM25Retriever
from rag.hybrid_retriever import HybridRetriever
from rag.ingestion import ingest_supplier_terms
from rag.vector_retriever import VectorRetriever
from services.data_service import DataService
from services.export_service import generate_markdown_summary
from services.llm_provider import LLMProvider

app = FastAPI(title="Trip Planner Prototype API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _deps() -> tuple[TripRepository, DataService, LLMProvider]:
    settings = get_settings()
    return TripRepository(settings.db_path), DataService(settings.data_dir), LLMProvider(settings)


class PlanTripRequest(BaseModel):
    raw_request: str = Field(..., min_length=5)
    use_llm_narration: bool = False


class ApproveTripRequest(BaseModel):
    customer_note: str = "Customer approved proposed itinerary"


class DisruptionRequest(BaseModel):
    message: str = Field(..., min_length=3)


class DecisionRequest(BaseModel):
    selected_option: dict[str, Any]
    item_decisions: dict[str, str]
    customer_note: str = ""


class RagAskRequest(BaseModel):
    question: str = Field(..., min_length=2)
    method: str = "hybrid"


@app.get("/api/health")
def health() -> dict[str, Any]:
    settings = get_settings()
    _, ds, _ = _deps()
    return {
        "status": "ok",
        "primary_provider": settings.llm_primary_provider,
        "primary_model": settings.gemini_primary_model,
        "gemini_configured": bool(settings.gemini_api_key),
        "openrouter_configured": bool(settings.openrouter_api_key),
        "inventory_counts": {
            "transport": len(ds.get_transport()),
            "hotels": len(ds.get_hotels()),
            "activities": len(ds.get_activities()),
            "transfers": len(ds.get_transfers()),
        },
    }


@app.get("/api/provider/verify")
def verify_provider() -> dict[str, Any]:
    _, _, llm = _deps()
    return llm.verify_gemini_models()


@app.get("/api/trips")
def list_trips() -> dict[str, Any]:
    repo, _, _ = _deps()
    return {"trips": repo.list_trips()}


@app.post("/api/trips")
def create_trip(body: PlanTripRequest) -> dict[str, Any]:
    repo, ds, llm = _deps()
    plan = run_planning_workflow(
        body.raw_request,
        repo=repo,
        data_service=ds,
        llm=llm,
        use_llm_narration=body.use_llm_narration,
    )
    trip = repo.get_trip(plan["trip_id"])
    ver = repo.get_trip_version(plan["trip_id"])
    explain = evaluate_itinerary_groundedness(trip, ver, [], ds)
    return {**plan, "trip": trip, "version": ver, "explainability": explain}


@app.get("/api/trips/{trip_id}")
def get_trip_detail(trip_id: str) -> dict[str, Any]:
    repo, ds, _ = _deps()
    hist = get_full_history(trip_id, repo)
    if not hist["trip"]:
        raise HTTPException(status_code=404, detail="Trip not found")
    ver = repo.get_trip_version(trip_id)
    explain = evaluate_itinerary_groundedness(hist["trip"], ver, hist["changes"], ds) if ver else None
    return {**hist, "current_version_data": ver, "explainability": explain}


@app.post("/api/trips/{trip_id}/approve")
def approve_trip(trip_id: str, body: ApproveTripRequest) -> dict[str, Any]:
    repo, ds, _ = _deps()
    res = approve_initial_trip(trip_id, repo, customer_note=body.customer_note)
    if not res.get("committed"):
        raise HTTPException(status_code=400, detail=res.get("reason", "Approval failed"))
    trip = repo.get_trip(trip_id)
    ver = repo.get_trip_version(trip_id)
    return {**res, "version": ver, "explainability": evaluate_itinerary_groundedness(trip, ver, repo.get_change_history(trip_id), ds)}


@app.post("/api/trips/{trip_id}/disruptions")
def submit_disruption(trip_id: str, body: DisruptionRequest) -> dict[str, Any]:
    repo, ds, llm = _deps()
    try:
        res = run_disruption_workflow(trip_id, body.message, repo=repo, data_service=ds, llm=llm)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return res


@app.post("/api/trips/{trip_id}/changes/{change_id}/decide")
def decide_changes(trip_id: str, change_id: str, body: DecisionRequest) -> dict[str, Any]:
    repo, ds, _ = _deps()
    res = apply_customer_decisions(
        trip_id=trip_id,
        change_id=change_id,
        selected_option=body.selected_option,
        item_decisions=body.item_decisions,
        repo=repo,
        data_service=ds,
        customer_note=body.customer_note,
    )
    trip = repo.get_trip(trip_id)
    ver = repo.get_trip_version(trip_id)
    explain = evaluate_itinerary_groundedness(trip, ver, repo.get_change_history(trip_id), ds) if (trip and ver) else None
    return {**res, "version": ver, "explainability": explain}


@app.get("/api/trips/{trip_id}/export")
def export_trip(trip_id: str) -> PlainTextResponse:
    repo, _, _ = _deps()
    try:
        md, _ = generate_markdown_summary(trip_id, repo, save_to_disk=True)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return PlainTextResponse(content=md, media_type="text/markdown")


@app.post("/api/rag/ask")
def rag_ask(body: RagAskRequest) -> dict[str, Any]:
    repo, _, llm = _deps()
    settings = get_settings()
    tracer = TraceManager(repo)
    run_id = tracer.new_run_id("RAG")
    chunks = ingest_supplier_terms(repo)
    if body.method == "bm25":
        retriever = BM25Retriever(chunks)
    elif body.method == "vector":
        retriever = VectorRetriever(chunks)
    else:
        retriever = HybridRetriever(chunks)

    use_llm = bool(settings.gemini_api_key or settings.openrouter_api_key)
    with tracer.trace_step(run_id, "rag_qa", f"retrieve_{body.method}") as tctx:
        qa = answer_supplier_question(body.question, retriever, llm=llm, use_llm=use_llm)
        groundedness = evaluate_rag_groundedness(qa)
        tctx["provider"] = qa["provider"]
        tctx["model"] = qa["model"]
        tctx["total_tokens"] = qa["tokens_used"]
        tctx["metadata"] = {"verdict": groundedness["verdict"], "citations": qa["citations"]}
    return {**qa, "groundedness": groundedness, "run_id": run_id}


@app.post("/api/rag/benchmark")
def rag_benchmark() -> dict[str, Any]:
    repo, _, _ = _deps()
    return run_retrieval_benchmark(repo, use_llm=False)


@app.get("/api/traces")
def list_traces(trip_id: str | None = None) -> dict[str, Any]:
    repo, _, _ = _deps()
    return {"traces": repo.get_traces(trip_id=trip_id)}


_DIST_DIR = ROOT / "frontend" / "dist"
if _DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(_DIST_DIR), html=True), name="frontend")
