# Synthetic Trip Planner Data

All records in this folder are fictional and intended only for a local prototype.
No real booking, payment, supplier account, or customer data is represented.

## Files
- `transport.json`: synthetic flights, train and bus options.
- `hotels.json`: synthetic accommodation inventory and check-in rules.
- `activities.json`: synthetic activities, fixed slots and preference tags.
- `transfers.json`: synthetic local transfers.
- `supplier_terms/`: fictional supplier policy documents for RAG ingestion.
- `test_cases.json`: eight acceptance scenarios.

## Data conventions
- Prices are in INR.
- Dates use ISO 8601 timestamps with the India UTC+05:30 offset.
- IDs are stable synthetic identifiers and can be used as foreign keys.
- Availability is illustrative and should be treated as prototype data, not live inventory.
- Supplier terms are the only permitted evidence for supplier-policy answers. If a question is not covered, answer `NOT FOUND`.

## Suggested demo scenario
Use two adults travelling Delhi to Goa from 5-9 February 2027. Plan a morning arrival, hotel check-in, airport transfer and a 17:00 sunset cruise. Then submit a cancellation notice for `FLT_DEL_GOI_001` or a missed-departure message. Verify that dependent items are reconsidered while unrelated items are preserved.
