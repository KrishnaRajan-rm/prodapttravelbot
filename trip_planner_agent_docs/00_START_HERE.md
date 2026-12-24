# Trip Planner — Agent Handoff Pack

## What to build
Build a local prototype for **Trip Planner That Copes When Plans Change**. The application plans trips using synthetic Indian travel inventory, detects disruption impacts, proposes partial replans, answers supplier-policy questions from synthetic documents, and records approvals and trip history.

## Read these files in order
1. `01_problem_statement.md` — requirements and boundaries.
2. `02_architecture.md` — components, workflows and decision ownership.
3. `03_implementation_plan.md` — recommended build order and priorities.
4. `04_file_structure.md` — expected repository layout.
5. `05_synthetic_data_spec.md` — exact data files and generation requirements.
6. `06_acceptance_tests.md` — minimum test scenarios and expected behavior.
7. `07_agent_build_instructions.md` — implementation rules and final handoff requirements.

## Build constraints
- Timebox: 2 hours 30 minutes. Prioritize a working end-to-end demo over breadth.
- Local prototype only. Use synthetic data. No real bookings, payments, supplier accounts or personal data.
- Use Python, a lightweight web UI (Streamlit is acceptable), LangGraph for orchestration if practical, and SQLite for persistence.
- Gemini is the primary LLM provider. Configure the requested model ID `gemini-3.5-flash-lite` as a setting, but verify availability at runtime. Add configurable Gemini fallbacks and OpenRouter free-model fallback discovery.
- Keep business rules deterministic in Python. Use the LLM for language understanding, extraction, explanation and recommendations.
- The app must continue to work in a limited/demo mode if an LLM provider is unavailable.

## Definition of done
A user can create a trip, view a day-by-day itinerary and budget, submit a disruption, review proposed changes, accept/reject changes, ask a supplier-terms question with citations or `NOT FOUND`, and inspect trip history/trace. The README explains how to run it. At least five tests pass, including missed departure.
