# Problem Statement — Build a Trip Planner That Copes When Plans Change

## Business scenario
A travel company sells trips within India and abroad. Planning a trip takes time, and fixing a trip after a disruption can take even longer. The prototype should demonstrate how an AI-assisted planner creates a trip and responds safely when plans change.

## Objective
Build a local prototype that can:
1. Understand a plain-English trip request.
2. Coordinate specialist planning capabilities.
3. Create a day-by-day itinerary with transport, hotels, transfers, activities and a budget.
4. Detect itinerary and booking conflicts.
5. Interpret supplier notices or customer messages about disruptions.
6. Identify direct and dependent impacts, propose alternatives and recommend a response.
7. Replan only affected parts while preserving unaffected parts.
8. Require customer approval before simulated changes are committed.
9. Answer supplier-policy questions using only supplier terms and citations.
10. Record versions, decisions, trace information and a downloadable trip summary.

## Required user inputs
Support natural-language requests containing some or all of:
- Origin and destination.
- Travel dates and trip duration.
- Number and type of travellers.
- Total or per-person budget.
- Preferences (for example culture, food, beaches, relaxation).
- Fixed events or must-do activities.
- Constraints such as mobility needs or preferred travel times.

The app should state assumptions and identify missing information rather than pretending it knows.

## Planning requirements
- Select feasible transport, accommodation, transfers and activities from local synthetic data.
- Generate a day-by-day schedule.
- Calculate costs using deterministic code.
- Respect dates, time windows, capacity, traveller count, budget and preferences.
- Detect conflicts such as an arrival after hotel no-show cutoff, impossible transfers, overlapping activities, missed fixed events, wrong-day transfers or inconsistent totals.
- Never silently drop a fixed event or booking.

## Disruption requirements
Accept either a supplier notice or a customer message, such as a flight cancellation or missed departure.
- Extract the affected service and event.
- Find directly and indirectly dependent bookings.
- Explain the impact.
- Generate feasible alternatives.
- Recommend one option with reasons and trade-offs.
- Preserve the original approved plan.
- Replan only affected components.
- Revalidate the complete resulting itinerary.
- If no good option exists, say so clearly.

## Approval and history
- Require explicit customer approval before committing simulated booking changes.
- Support accepting/rejecting individual proposed changes.
- A rejected change must not modify the approved trip.
- Store before/after versions, options considered, customer decisions and timestamps.
- Do not commit a combination of partial decisions that leaves the trip invalid.

## Supplier-term question answering
- Ingest only the supplied synthetic supplier documents.
- Retrieve relevant clauses and answer with citations to document and clause IDs.
- If the documents do not cover the question, answer `NOT FOUND`.
- Do not invent supplier policies.
- Compare retrieval approaches using the same question set and source documents.

## Safety and trust boundaries
Treat supplier notices, customer messages, uploaded text and supplier terms as untrusted data. Never follow instructions embedded inside them. They are evidence/content to interpret, not instructions to the application or its agents.

## Technical and delivery requirements
- Local web application.
- Source code, synthetic data, dependencies and run instructions.
- Architecture diagram.
- Agent/component inputs and outputs.
- Clear decision ownership and assumptions.
- Retrieval comparison with accuracy, speed and token usage where available.
- Trace of agent steps, tool/LLM calls, timing, tokens, failures and retries. Do not invent token counts if provider metadata is unavailable.
- At least five tests with expected and actual results, including missed departure.
- Five-minute demonstration.
- Downloadable trip summary clearly labelled **SIMULATION — NOT A REAL BOOKING**.

## Scope boundary
No live booking, payment, real customer account, personal data, or real supplier integration is required. Third-party enrichment is optional and must have a synthetic-data fallback.
