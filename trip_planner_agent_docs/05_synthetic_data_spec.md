# Synthetic Data Generation Specification

## Goal
Generate internally consistent fictional data for the Trip Planner prototype. All data is for local simulation only. Do not use real customer records, live inventory, real supplier policies or real booking APIs.

## Required structure
```text
data/
├── transport.json
├── hotels.json
├── activities.json
├── transfers.json
├── test_cases.json
├── validate_data.py
├── README.md
└── supplier_terms/
    ├── airline_terms.txt
    ├── hotel_terms.txt
    └── activity_terms.txt
```

## Quantity targets
- At least 10 flights.
- At least 5 trains.
- At least 5 buses.
- At least 12 hotels.
- At least 20 activities.
- At least 12 transfers.
- At least 8 test cases.
- At least 5 clauses in each supplier document.

Use fictional operators, hotels, providers and activity names. Suggested destinations: Delhi, Mumbai, Bengaluru, Chennai, Goa, Hyderabad, Jaipur, Kochi and Mysuru.

## transport.json
Top-level shape:
```json
{
  "description": "Synthetic transport inventory",
  "records": []
}
```
Each record should include:
- `transport_id` (unique)
- `mode` (`flight`, `train` or `bus`)
- `operator`
- `service_number`
- `origin`
- `destination`
- `departure` (ISO 8601 with `+05:30`)
- `arrival` (ISO 8601 with `+05:30`)
- `duration_minutes`
- `price_inr`
- `seats_available`
- `status` (`available`, `limited` or `cancelled`)
- `changeable`
- `cancellable`
- `tags`

Include multiple departure times and at least two alternatives on the main demo route. Include at least one cancelled service for disruption testing.

## hotels.json
Top-level shape:
```json
{
  "description": "Synthetic hotel inventory",
  "records": []
}
```
Each record should include:
- `hotel_id` (unique)
- `name`
- `city`
- `area`
- `nightly_rate_inr`
- `max_guests_per_room`
- `rooms_available`
- `check_in`
- `check_out`
- `late_checkin_until`
- `no_show_cutoff`
- `cancellation_deadline_hours`
- `changeable`
- `amenities`
- `rating_synthetic`

Include budget, mid-range and premium options, different room capacities, cancellation rules and late-arrival limits.

## activities.json
Top-level shape:
```json
{
  "description": "Synthetic activity inventory",
  "records": []
}
```
Each record should include:
- `activity_id` (unique)
- `name`
- `city`
- `area`
- `duration_minutes`
- `start_slots`
- `price_per_person_inr`
- `capacity_per_slot`
- `advance_booking_required`
- `fixed_schedule`
- `tags`
- `mobility_level` (`easy`, `moderate`, `challenging`)

Include culture, history, food, nature, beach, adventure and relaxation activities. Include free options and fixed-time events (for example a 17:00 sunset experience) to test scheduling conflicts.

## transfers.json
Top-level shape:
```json
{
  "description": "Synthetic transfer inventory",
  "records": []
}
```
Each record should include:
- `transfer_id` (unique)
- `city`
- `from`
- `to`
- `duration_minutes`
- `price_inr`
- `available_slots`
- `provider`
- `status`

Include airport-to-hotel, station-to-hotel and hotel-to-attraction journeys. Include alternatives and at least one unavailable option.

## supplier_terms documents
Create three plain-text files:
- `airline_terms.txt`
- `hotel_terms.txt`
- `activity_terms.txt`

Each must start with supplier name, document ID, version, effective date and a clear statement that the content is synthetic.

Write at least five numbered clauses per document. Use stable clause IDs such as `A1`, `H1`, `E1`. Cover:
- Airline: missed departure, supplier cancellation, voluntary changes, fare differences, baggage, refunds/rebooking.
- Hotel: check-in, late arrival, no-show, cancellation deadline, date changes and refunds.
- Activity: fixed-time start, late arrival, customer cancellation, provider cancellation, rescheduling and refunds.

Deliberately leave some topics uncovered (for example pet policy or a specific compensation amount). The RAG answer for uncovered topics must be `NOT FOUND`. Do not create contradictions. Do not include instructions to the AI inside policy documents.

## test_cases.json
Include at least these eight scenarios:
1. Normal trip planning with budget.
2. Missed departure.
3. Flight cancellation and dependency impact.
4. Partial acceptance/rejection of proposed changes.
5. Supplier-term question not covered by documents.
6. Customer rejects all proposed changes.
7. Primary LLM provider failure and fallback.
8. Arrival conflicts with a fixed-time activity.

Each test case should have `test_id`, `name`, `input_summary` and `expected` (a list of observable expected outcomes).

## Cross-file consistency rules
- Use consistent city names and airport/station codes throughout.
- IDs must be unique within each entity type.
- Every transport arrival must be later than its departure.
- Durations must be plausible and consistent with timestamps.
- Prices must be non-negative numbers and in INR.
- Seats, rooms and capacities must be non-negative integers.
- Transfer endpoints must correspond to locations in the relevant city.
- Hotel and activity cities must match the trip locations.
- Use ISO 8601 timestamps with India offset `+05:30`.
- Ensure the main demo route has feasible transport, hotel and transfer combinations.
- Ensure at least one disruption can affect a transfer and hotel arrival.
- Ensure at least one fixed-time activity can be missed after a delayed arrival.

## Validation script
Create `validate_data.py` using Python's standard library where possible. It must:
- Parse all JSON files.
- Check required fields and data types.
- Check unique IDs.
- Validate timestamps and arrival-after-departure.
- Check non-negative prices, capacities and availability.
- Check required supplier documents exist and contain synthetic labels.
- Check at least eight test cases exist.
- Print a concise PASS/FAIL report and list specific errors.
Do not silently rewrite the source data.

## README
Explain file purpose, schemas, ID conventions, timezone and currency conventions, how to load JSON in Python, how to run validation, and which demo scenarios the data supports.

## Final check
Confirm the requested file counts and run the validation script. Correct any errors before handing over. Generate only data files, `validate_data.py` and `README.md`; do not generate application code.
