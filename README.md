# Trip Planner That Copes When Plans Change (Local Prototype)

> **SIMULATION — NOT A REAL BOOKING.** All transport, hotels, transfers, activities, prices, and supplier terms are synthetic prototype records stored locally. No real bookings, payments, or external travel accounts are used.

---

## 1. Quick Start

### Portable One-Command Setup (Recommended for a New Laptop)
Runs all preprocessing sequentially (`.env` creation, dependency check, synthetic data validation, SQLite DB initialization, RAG clause ingestion, 10-question retrieval benchmark, React build, and automated tests) and launches the unified app at `http://127.0.0.1:8000`:
```powershell
python setup_and_run.py --install --launch
```
Or run preprocessing only without launching:
```powershell
python setup_and_run.py
```

### Manual Setup (Optional)
```powershell
pip install -r requirements.txt
```

### Configure Environment (Optional LLM Keys)
Copy `.env.example` to `.env` and add keys if you want live LLM calls (never commit `.env`):
```powershell
Copy-Item .env.example .env
```
If no API keys are provided (or if external providers fail/rate-limit), the prototype automatically operates in deterministic fallback mode so planning, disruptions, approvals, RAG Q&A, and tracing continue to work end-to-end.

### Validate Synthetic Data
```powershell
python trip_planner_synthetic_data/validate_data.py
```

### Run Automated Acceptance Tests
```powershell
python -m unittest discover -s tests -v
```

### Run End-to-End CLI Demo (Produces Real Trace & Summary)
```powershell
python scripts/run_demo.py
```
Generated artifacts from the real run:
- Summary: `generated/trip_summaries/<TRIP_ID>_v3_summary.md`
- Execution Trace & History: `generated/demo_trace.json`
- Retrieval Benchmark: `generated/retrieval_benchmark.json`

### Launch Local Web UI (React + FastAPI — Recommended)
Terminal 1 (FastAPI Backend):
```powershell
uvicorn api.main:app --host 127.0.0.1 --port 8000
```
Terminal 2 (React Vite Frontend):
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

### Launch Alternative Streamlit UI
```powershell
streamlit run app.py
```

---

## 2. Architecture Diagram

```mermaid
flowchart TD
    U[Customer Plain-English Request] --> RA[Request Understanding Agent]
    RA --> ORC[Planning Orchestrator]
    ORC --> TA[Transport Agent]
    ORC --> HA[Hotel Agent]
    ORC --> AA[Activities & Transfers Agent]
    TA --> IB[Itinerary & Budget Builder]
    HA --> IB
    AA --> IB
    IB --> VAL[Deterministic Validation Service]
    VAL -->|Cutoff Conflict & Retry Available| ORC
    VAL -->|Valid / Flagged| PROP[Proposed v1 in SQLite]
    PROP -->|Explicit Customer Approval| APPR[Approved Trip Version]

    DIS[Supplier Notice / Customer Message] --> DA[Disruption Interpreter Agent]
    DA --> DEP[Dependency Traversal BFS]
    DEP --> DORC[Partial Replan Orchestrator]
    DORC --> VAL2[Revalidate Candidate Options]
    VAL2 --> OPT[Ranked Options & Recommendation]
    OPT -->|Per-Item Accept / Reject| AM[Approval Manager + Combined Validator]
    AM -->|Valid & >=1 Accepted| NEWV[Commit New Approved Version]
    AM -->|Rejected All / Invalid Combo| KEEP[Preserve Approved Version]

    TERMS[Supplier Terms .txt] --> ING[Clause Ingestion -> SQLite]
    Q[Policy Question] --> RET[Hybrid RRF Retriever: BM25 + LSA Vector]
    ING --> RET
    RET --> RAG[Grounded Answer + Citation Verifier]
    RAG --> ANS[Cited Answer or NOT FOUND]
```

---

## 3. Agent & Component Contracts (Inputs / Outputs)

| Component | Receives | Passes On |
|---|---|---|
| `agents/request_agent.py` | Raw English request (treated as untrusted data) | `TripRequest` (origin, destination, dates, travellers, budget, constraints, fixed events, assumptions, missing fields) |
| `agents/transport_agent.py` | `TripRequest` + synthetic `transport.json` | Selected outbound & return transport + candidate alternatives + preference notes |
| `agents/hotel_agent.py` | `TripRequest` + outbound arrival + `hotels.json` | Selected hotel (checking room capacity, no-show cutoff, remaining budget) + alternatives |
| `agents/activities_agent.py` | `TripRequest` + outbound + hotel + `activities.json` + `transfers.json` | Arrival transfer, fixed events, preference-matched activities (with `depends_on` edges) |
| `agents/itinerary_agent.py` | Outputs of specialist agents | Chronological day-by-day itinerary, normalized bookings, overview text |
| `services/budget_service.py` | Active bookings, target budget, travellers | Deterministic INR line items, total cost, remaining/shortfall (`calculated_by="deterministic_python"`) |
| `services/validation_service.py` | Bookings + trip metadata | `valid` flag, errors (no-show cutoffs, wrong-day/impossible transfers, arrival vs fixed-event conflicts, overlaps, capacity), warnings |
| `agents/disruption_agent.py` | Untrusted supplier notice / customer message + current bookings | `DisruptionEvent` (`disruption_type`, `service_id`, `target_booking_id`) |
| `services/dependency_service.py` | `target_booking_id` + bookings | Transitive dependent bookings via BFS over `depends_on` |
| `orchestration/disruption_graph.py` | Current approved trip + `DisruptionEvent` + dependents | Candidate partial-replan options, atomic per-item changes, preserved booking IDs, recommendation |
| `audit/approval_manager.py` | `change_id`, selected option, per-item `accept`/`reject` | Revalidates combined accepted set; commits new SQLite version only if valid and `>=1` change accepted |
| `rag/*` | Supplier terms `.txt` + policy question | Retrieved clause chunks (`TERMS-* / Clause`), citation-verified answer or `NOT FOUND` |

---

## 4. Decision Ownership

| Decision | Owner |
|---|---|
| Workflow step order & bounded retries | Orchestrator (`orchestration/planning_graph.py`, `disruption_graph.py`) |
| Natural-language extraction & summarization | LLM (Gemini primary -> Gemini fallback -> OpenRouter free -> deterministic fallback) |
| Candidate filtering, arithmetic, and INR totals | Deterministic Python (`services/budget_service.py`, planners) |
| Schedule, cutoff, transfer, capacity, and conflict checks | Deterministic Validator (`services/validation_service.py`) |
| Which bookings are approved, accepted, or rejected | Customer (explicit UI/API confirmation required) |
| Blocking unsafe partial approvals | Approval Manager + Validator (`audit/approval_manager.py`) |
| Grounded supplier-policy evidence | Retrieval Engine + Citation Verifier (`rag/`) |
| Durable versions, history, and execution traces | SQLite Repository (`database/repository.py`) |

---

## 5. Design Choices & Assumptions

- **Orchestration choice:** Built an explicit typed-state workflow orchestrator (`orchestration/state.py`, `planning_graph.py`, `disruption_graph.py`) modeled on state-graph workflows instead of adding an unconfigured `langgraph` dependency, as permitted by `07_agent_build_instructions.md` when optimizing for reliability and zero dependency conflicts.
- **LLM strategy & safety:** Configured `GEMINI_PRIMARY_MODEL=gemini-3.5-flash-lite` in `.env.example` and `config/settings.py` with runtime verification (`LLMProvider.verify_gemini_models()`), configurable Gemini fallback IDs, OpenRouter dynamic free-model discovery (`https://openrouter.ai/api/v1/models`), bounded retries (`LLM_MAX_RETRIES`), and deterministic fallback when offline. Token counts are recorded only when returned by the provider (`None` otherwise — never fabricated). All customer/supplier/policy texts are treated strictly as untrusted data.
- **Partial replanning boundary:** Only bookings matching the disrupted service or reachable via `depends_on` edges (e.g., arrival transfer, check-in hotel, same-day activities) are modified; later-day activities and return transport remain untouched.

---

## 6. Retrieval Comparison (10-Question Benchmark)

Evaluated on the same 10 supplier-policy questions (7 answerable across `TERMS-AIR-001`, `TERMS-HOTEL-001`, `TERMS-ACTIVITY-001`, plus 3 `NOT FOUND` / prompt-injection cases) in deterministic extractive mode (`generated/retrieval_benchmark.json`):

| Method | Hit@3 (%) | Answer Accuracy (%) | Total Latency (ms) | Avg Latency (ms/query) | Tokens Used |
|---|---:|---:|---:|---:|---|
| `bm25` (Okapi BM25) | 100.0% | 100.0% | 2.46 ms | 0.25 ms | unavailable (deterministic mode) |
| `vector` (TF-IDF + LSA Cosine) | 100.0% | 100.0% | 34.42 ms | 3.44 ms | unavailable (deterministic mode) |
| **`hybrid` (BM25 + Vector RRF)** | **100.0%** | **100.0%** | **33.92 ms** | **3.39 ms** | **unavailable (deterministic mode)** |

**Chosen approach & justification:** **`hybrid` (Reciprocal Rank Fusion, `k=60`)** is selected as the default retriever. While BM25 is fastest on exact terms (`0.25 ms/query`) and LSA Vector handles phrasing variations (`3.44 ms/query`), Hybrid RRF matches `100.0%` accuracy at `3.39 ms/query` while protecting against both exact clause-ID misses and semantic paraphrasing.

---

## 7. Automated Test Results

Executed `python -m unittest discover -s tests -v`: **12 / 12 passed** (`2.368s`), covering TC01–TC08 and all invariants:
- `test_tc01_normal_trip_planning_delhi_goa` — PASS
- `test_sample_request_chennai_hyderabad` — PASS
- `test_tc08_fixed_event_and_hotel_conflicts_detected` — PASS
- `test_tc02_missed_departure_flow` — PASS
- `test_tc03_flight_cancellation_and_prompt_injection_guard` — PASS
- `test_tc04_partial_approval_and_invalid_combination_blocked` — PASS
- `test_tc06_reject_all_changes` — PASS
- `test_tc05_not_found_and_injection` — PASS
- `test_grounded_citations_present` — PASS
- `test_retrieval_benchmark_runs_all_three` — PASS
- `test_tc07_gemini_fails_falls_back_to_openrouter_and_traces` — PASS
- `test_all_providers_fail_no_fabricated_success` — PASS

---

## 8. Five-Minute Demo Script

1. **Start app:** `streamlit run app.py`
2. **Plan Trip (Tab 1 & 2):** Load the **Delhi -> Goa Demo** preset (`Two adults, Delhi to Goa, 5-9 Feb 2027, INR 35,000...`), click **Plan Trip**, review deterministic INR breakdown, assumptions, preference decisions, and day-by-day schedule, then click **Approve & Lock Simulated Trip** (`v2`).
3. **Trigger Disruption (Tab 3):** Select **Supplier Cancellation: FLT_DEL_GOI_001** (or **Missed Departure: 07:30 Delhi-Goa flight**), click **Analyze Disruption**, and show:
   - Affected bookings (`BOOK_OUTBOUND_01`, `BOOK_TRF_ARRIVAL_01`, `BOOK_HOTEL_01`, `BOOK_ACT_01`) vs preserved bookings (`BOOK_ACT_02`, `BOOK_RETURN_01`).
   - Recommended `OPT_1` (`CloudWing CW 408` `11:15->13:50`) vs `OPT_2`/`OPT_3` (showing why `19:15`/`22:50` arrivals force sunset cruise reschedule or hotel switch).
4. **Partial Approval Guard (Tab 3):** Select `OPT_3`, accept only the flight and reject the hotel/cruise change, and click **Submit Selected Decisions** to show the validator blocking the invalid partial commit. Then accept `OPT_1` to commit `v3`.
5. **Supplier Terms Q&A & Benchmark (Tab 4):** Ask `"Until what time does Palm Courtyard hold a room for late arrival?"` (cites `[TERMS-HOTEL-001 / H2]`), then ask `"Are pet carriers allowed?"` (`NOT FOUND`), and run the 10-question retrieval benchmark.
6. **Audit, Trace & Export (Tab 5):** Inspect `v1`/`v2`/`v3` version history, SQLite execution trace rows, and download the Markdown summary labelled `SIMULATION — NOT A REAL BOOKING`.

---

## 9. Known Limitations & What Does Not Work Yet

- **Synthetic inventory only:** Flights, trains, buses, hotels, transfers, activities, and supplier policies are local JSON/TXT files; no live GDS, weather API, or payment gateway is connected.
- **Offline vector embeddings:** Vector retrieval uses `scikit-learn` TF-IDF + TruncatedSVD (LSA) rather than downloading a remote transformer model so benchmarks run deterministically offline.
- **Single-city stay structure:** Current planning models one origin-destination round trip with one primary hotel stay; multi-city legs (e.g., Chennai -> London -> Edinburgh -> Chennai) are not implemented yet.
- **No external OTel collector:** Traces are persisted in SQLite (`execution_traces`) and exported to JSON rather than shipped to an external observability server.
