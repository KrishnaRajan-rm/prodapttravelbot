"""Run a full real end-to-end demo (request -> approval -> disruption -> partial/full approval -> RAG -> export) and save trace."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audit.approval_manager import apply_customer_decisions, approve_initial_trip
from audit.history_manager import get_full_history
from database.repository import TripRepository
from orchestration.disruption_graph import run_disruption_workflow
from orchestration.planning_graph import run_planning_workflow
from rag.answer_generator import answer_supplier_question
from rag.benchmark import run_retrieval_benchmark
from rag.hybrid_retriever import HybridRetriever
from rag.ingestion import ingest_supplier_terms
from services.data_service import DataService
from services.export_service import generate_markdown_summary
from services.llm_provider import LLMProvider


def main() -> None:
    db_path = ROOT / "generated" / "demo_run.db"
    if db_path.exists():
        db_path.unlink()
    repo = TripRepository(db_path)
    ds = DataService()
    llm = LLMProvider()

    # 1. Plan trip (Delhi -> Goa demo)
    plan = run_planning_workflow(
        "Two adults, Delhi to Goa, 5-9 Feb 2027, INR 35,000 total, prefers culture and relaxed beaches, "
        "morning flight preferred, must include 17:00 Dona Paula Sunset Cruise.",
        repo=repo,
        data_service=ds,
        llm=llm,
    )
    trip_id = plan["trip_id"]
    print(f"[1] Planned {trip_id} v{plan['version_number']} valid={plan['validation']['valid']} cost=INR {plan['budget']['total_cost_inr']}")

    # 2. Approve initial plan
    app1 = approve_initial_trip(trip_id, repo, customer_note="Approved initial Delhi-Goa itinerary")
    print(f"[2] Approved initial plan: v{app1['version_number']}")

    # 3. Disruption: Supplier cancels FLT_DEL_GOI_001
    disr = run_disruption_workflow(
        trip_id,
        "SUPPLIER NOTICE: SkyTrail Air flight FLT_DEL_GOI_001 on 2027-02-05 has been cancelled.",
        repo=repo,
        data_service=ds,
        llm=llm,
    )
    print(f"[3] Disruption {disr['change_id']} affected={len(disr['affected_bookings'])} preserved={len(disr['preserved_bookings'])}")
    print(f"    Recommendation: {disr['recommendation_reason']}")

    # 4. Customer accepts recommended option
    rec_opt = next(o for o in disr["options"] if o["option_id"] == disr["recommended_option_id"])
    decisions = {c["change_item_id"]: "accept" for c in rec_opt["changes"]}
    app2 = apply_customer_decisions(trip_id, disr["change_id"], rec_opt, decisions, repo, ds, "Accepted CloudWing 11:15 flight + transfer update")
    print(f"[4] Committed updated plan: v{app2['version_number']} cost=INR {app2['budget']['total_cost_inr']}")

    # 5. RAG Q&A + Benchmark
    chunks = ingest_supplier_terms(repo)
    hyb = HybridRetriever(chunks)
    qa_hit = answer_supplier_question("If SkyTrail Air cancels my flight, what are my options?", hyb, llm=llm, use_llm=False)
    qa_miss = answer_supplier_question("Are pet carriers allowed?", hyb, llm=llm, use_llm=False)
    print(f"[5] RAG Hit: {qa_hit['answer']}")
    print(f"    RAG Miss: {qa_miss['answer']}")

    bench = run_retrieval_benchmark(repo, use_llm=False)
    bench_path = ROOT / "generated" / "retrieval_benchmark.json"
    bench_path.write_text(json.dumps(bench, indent=2), encoding="utf-8")
    print(f"[6] Benchmark saved to {bench_path}: recommended={bench['recommended_method']}")

    # 6. Export summary & trace
    md, md_path = generate_markdown_summary(trip_id, repo, save_to_disk=True)
    hist = get_full_history(trip_id, repo)
    trace_payload = {
        "trip_id": trip_id,
        "model_setting": llm.settings.gemini_primary_model,
        "prompt_versions": {"request": "req-v1.0", "itinerary": "itin-v1.0", "disruption": "disr-v1.0", "rag": "rag-v1.0"},
        "versions": hist["versions"],
        "changes": hist["changes"],
        "approvals": hist["approvals"],
        "traces": hist["traces"],
    }
    trace_path = ROOT / "generated" / "demo_trace.json"
    trace_path.write_text(json.dumps(trace_payload, indent=2), encoding="utf-8")
    print(f"[7] Summary saved to {md_path}")
    print(f"[8] Full trace saved to {trace_path} ({len(hist['traces'])} trace rows)")


if __name__ == "__main__":
    main()
