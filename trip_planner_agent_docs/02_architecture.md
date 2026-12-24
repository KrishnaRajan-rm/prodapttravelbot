# Architecture

## Design principles
- Keep the prototype modular but small.
- Use Python functions/modules as specialist agents; do not require every component to make an LLM call.
- Use LangGraph to coordinate workflows if it can be integrated quickly.
- Use SQLite as the durable source of truth.
- Use deterministic code for calculations, constraints, approvals and persistence.
- Use LLMs for language understanding, extraction, summarization and recommendations.
- Keep the RAG subsystem separate from the main planning chain.

## Four subsystems

### 1. Trip Planning Engine
Responsibilities:
- Parse request and extract structured trip constraints.
- Select transport, hotels, activities and transfers.
- Calculate budget.
- Build itinerary.
- Validate time, location, date, capacity, preference and budget constraints.

Suggested components:
- Request Understanding
- Transport Planner
- Hotel Planner
- Activities Planner
- Budget Calculator
- Itinerary Builder
- Review/Validation

### 2. Disruption Management Engine
Responsibilities:
- Parse supplier notices and customer disruption messages.
- Identify affected booking/service.
- Traverse booking dependencies.
- Assess direct and downstream impacts.
- Generate alternatives and trade-offs.
- Propose partial replan.
- Validate the complete proposed trip.

Example dependency:
```text
Flight -> Airport transfer -> Hotel arrival/check-in
                         -> Same-day fixed-time activity
```
A flight change may affect all dependent items, but should not automatically change unrelated return transport or later activities.

### 3. Knowledge and Retrieval Engine
Responsibilities:
- Load synthetic supplier-term documents.
- Split documents into clause-level chunks.
- Retain document ID, supplier, version and clause ID metadata.
- Compare keyword/BM25, vector and hybrid retrieval.
- Generate grounded answers with citations.
- Return `NOT FOUND` when evidence is absent.

Suggested retrieval methods:
- BM25 using `rank-bm25` or a simple keyword baseline.
- Vector retrieval using an available embedding model.
- Hybrid retrieval using reciprocal-rank fusion (RRF) or a documented score combination.

Use the same fixed question set and same answer-generation model/prompt when comparing retrieval methods.

### 4. State, Approval and Audit
Responsibilities:
- Persist trip and booking state.
- Store approved versions and proposed versions.
- Record per-change accept/reject decisions.
- Preserve history.
- Record execution traces.
- Export a simulation summary.

SQLite is the source of truth. In-memory objects may be used during a workflow but must not be the only record of approved state.

## Main planning workflow

```mermaid
flowchart TD
    A[Customer trip request] --> B[Request understanding]
    B --> C[Orchestrator]
    C --> D[Transport planner]
    C --> E[Hotel planner]
    C --> F[Activities planner]
    C --> G[Transfer planner]
    D --> H[Itinerary builder]
    E --> H
    F --> H
    G --> H
    H --> I[Budget calculation]
    I --> J[Review and validation]
    J -->|Issues found| C
    J -->|Valid| K[Show proposed trip]
    K --> L[Customer approval]
    L -->|Approved| M[Persist trip version]
    L -->|Rejected/edited| K
```

## Disruption workflow

```mermaid
flowchart TD
    A[Supplier notice or customer message] --> B[Interpret disruption]
    B --> C[Find affected booking]
    C --> D[Traverse dependencies]
    D --> E[Impact analysis]
    E --> F[Generate alternatives]
    F --> G[Partial replanning]
    G --> H[Validate full itinerary]
    H -->|Invalid| F
    H -->|Valid| I[Present options and recommendation]
    I --> J[Customer accepts/rejects each change]
    J --> K[Validate accepted combination]
    K -->|Valid| L[Commit new version]
    K -->|Invalid| I
```

## RAG workflow

```mermaid
flowchart TD
    A[Supplier terms files] --> B[Parse and chunk by clause]
    B --> C[Store text and metadata]
    D[User policy question] --> E[Retriever]
    C --> E
    E --> F[Evidence and source clauses]
    F --> G[Grounded answer generation]
    G --> H{Evidence supports answer?}
    H -->|Yes| I[Answer with citations]
    H -->|No| J[NOT FOUND]
```

## Suggested database entities
Keep schema minimal. Suggested tables:
- `trips`
- `bookings`
- `preferences`
- `trip_versions`
- `change_history`
- `approvals`
- `execution_traces`
- `supplier_terms`
- `term_chunks`

Store timestamps in ISO format. Use stable synthetic IDs from the data files.

## Booking dependency representation
Each booking should be able to store:
- `booking_id`
- `booking_type`
- `date` or start/end timestamps
- `location`
- `status`
- `depends_on` (IDs of upstream bookings)
- `changeable`
- `source_record_id`

For example:
```json
{
  "booking_id": "HOTEL_BOOKING_01",
  "booking_type": "hotel",
  "date": "2027-02-05",
  "depends_on": ["FLIGHT_BOOKING_01"],
  "status": "approved",
  "changeable": true
}
```

## Decision ownership

| Decision | Owner |
|---|---|
| Which specialist runs and when | Orchestrator |
| Transport/hotel/activity candidate selection | Relevant planner |
| Arithmetic and budget totals | Deterministic Python service |
| Time/dependency/conflict validation | Validation service |
| Whether a change is accepted | Customer |
| Whether an accepted combination is safe to commit | Approval manager + validator |
| Supplier-term evidence | Retrieval service |
| Final persistence/version creation | State/repository layer |

## LLM provider strategy
- Primary provider: Gemini.
- Primary model setting: `gemini-3.5-flash-lite` as requested; verify model availability at runtime.
- Configure one or more Gemini fallback model IDs.
- OpenRouter is the secondary provider. Discover currently available free models dynamically where possible; filter for required capabilities.
- Keep provider/model names in environment variables/config, not scattered through code.
- Implement timeout, bounded retry, rate-limit handling and provider failover.
- Normalize provider responses.
- Log provider, model, prompt version, duration, status and token usage when returned by provider.
- If usage metadata is unavailable, record it as unavailable; never fabricate it.
- If all providers fail, preserve state and show a clear error or deterministic demo fallback.

## Recommended project structure
See `04_file_structure.md`.
