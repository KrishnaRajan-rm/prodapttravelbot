# Implementation Plan

## Timebox
The coding window is 2 hours 30 minutes. Build one reliable end-to-end flow first. Avoid spending too long on elaborate agent autonomy or UI polish.

## Phase 1 — Setup (5–10 min)
- Create Python environment and install minimum dependencies.
- Create `.env.example` and settings module.
- Create SQLite database connection.
- Start a minimal Streamlit app.
- Confirm app launches.

## Phase 2 — Synthetic data and persistence (10–15 min)
- Generate/load transport, hotels, activities and transfers JSON.
- Load supplier-term text files.
- Add basic SQLite schema/repository.
- Validate JSON and stable IDs.
- Use the specification in `05_synthetic_data_spec.md`.

## Phase 3 — Trip planning (30–40 min)
Implement:
1. Request parsing into a Pydantic model or equivalent.
2. Transport selection.
3. Hotel selection.
4. Activity and transfer selection.
5. Deterministic budget calculation.
6. Itinerary generation.
7. Conflict validation.

Start with deterministic selection rules. Add LLM interpretation after the basic workflow works.

## Phase 4 — Disruption handling (25–30 min)
- Parse a cancellation or missed-departure message.
- Match it to a booking/service.
- Find dependencies.
- Compute impacts.
- Generate replacement options.
- Replan affected components only.
- Revalidate the complete trip.
- Show a recommendation and alternatives.

## Phase 5 — RAG and benchmark (20–25 min)
- Ingest clause-level supplier documents.
- Implement BM25/keyword baseline.
- Implement vector retrieval if feasible.
- Implement hybrid retrieval if feasible.
- Answer with citations and `NOT FOUND`.
- Run the same questions against each retrieval method.
- Record retrieval accuracy, latency and token usage where available.
- If vector retrieval cannot be completed in time, document the limitation and retain a working keyword baseline.

## Phase 6 — Approval, history and trace (15–20 min)
- Add per-change accept/reject controls.
- Validate accepted changes as a combined plan.
- Preserve the old approved version.
- Persist new version only after approval and validation.
- Record change history and execution trace.

## Phase 7 — UI and export (10–15 min)
Minimum UI sections:
- Create Trip
- View Itinerary and Budget
- Submit Disruption
- Review Proposed Changes
- Accept/Reject Changes
- Supplier Terms Q&A
- Trip History / Trace
- Download Summary

Summary must clearly say `SIMULATION — NOT A REAL BOOKING`.

## Phase 8 — Tests and demo (10–15 min)
- Run the mandatory tests in `06_acceptance_tests.md`.
- Fix the most serious issues.
- Prepare a five-minute demo.
- Ensure the app can be started from README instructions.

## Priority order

### P0 — Must work
- App starts.
- Trip request produces itinerary.
- Budget totals are calculated by code.
- At least one disruption scenario works.
- Affected dependencies are identified.
- Customer approval is required.
- Original plan is preserved.
- Supplier Q&A cites evidence or says `NOT FOUND`.
- At least five tests, including missed departure.

### P1 — Important
- Partial accept/reject.
- SQLite version/history persistence.
- Trace of agent steps and provider failures.
- Retrieval comparison.

### P2 — Bonus
- Multiple model comparisons.
- Rich UI and charts.
- Weather enrichment.
- More destinations and preferences.
- Resume interrupted workflows.

## Build discipline
- Run the app after every major phase.
- Keep a working version at all times.
- Do not make every agent an LLM call.
- Do not let the LLM perform arithmetic or directly commit changes.
- Prefer a small complete workflow over many incomplete features.
