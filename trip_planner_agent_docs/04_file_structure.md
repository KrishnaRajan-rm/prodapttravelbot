# Recommended File Structure

```text
trip-planner/
├── app.py
├── requirements.txt
├── .env
├── .env.example
├── .gitignore
├── config/
│   ├── settings.py
│   └── model_config.py
├── agents/
│   ├── request_agent.py
│   ├── transport_agent.py
│   ├── hotel_agent.py
│   ├── activities_agent.py
│   ├── budget_agent.py
│   ├── itinerary_agent.py
│   ├── review_agent.py
│   ├── disruption_agent.py
│   └── rag_agent.py
├── orchestration/
│   ├── state.py
│   ├── planning_graph.py
│   └── disruption_graph.py
├── services/
│   ├── llm_provider.py
│   ├── data_service.py
│   ├── dependency_service.py
│   ├── validation_service.py
│   ├── budget_service.py
│   └── export_service.py
├── rag/
│   ├── ingestion.py
│   ├── bm25_retriever.py
│   ├── vector_retriever.py
│   ├── hybrid_retriever.py
│   ├── answer_generator.py
│   ├── citation_verifier.py
│   └── benchmark.py
├── database/
│   ├── connection.py
│   ├── schema.sql
│   └── repository.py
├── audit/
│   ├── approval_manager.py
│   ├── history_manager.py
│   └── trace_manager.py
├── data/
│   ├── transport.json
│   ├── hotels.json
│   ├── activities.json
│   ├── transfers.json
│   ├── test_cases.json
│   ├── README.md
│   └── supplier_terms/
├── prompts/
│   ├── request_prompt.txt
│   ├── itinerary_prompt.txt
│   ├── disruption_prompt.txt
│   └── rag_prompt.txt
├── tests/
│   ├── test_planning.py
│   ├── test_disruptions.py
│   ├── test_approvals.py
│   ├── test_rag.py
│   └── test_failures.py
├── docs/
│   ├── 00_START_HERE.md
│   ├── 01_problem_statement.md
│   ├── 02_architecture.md
│   ├── 03_implementation_plan.md
│   ├── 04_file_structure.md
│   ├── 05_synthetic_data_spec.md
│   ├── 06_acceptance_tests.md
│   └── 07_agent_build_instructions.md
└── generated/
    └── trip_summaries/
```

## Module responsibilities

| Folder | Responsibility |
|---|---|
| `agents/` | Small specialist functions for planning, disruption and RAG |
| `orchestration/` | LangGraph state and workflow definitions |
| `services/` | LLM provider, data loading, calculations and validation |
| `rag/` | Document ingestion, retrieval, grounded answers and benchmarks |
| `database/` | SQLite connection, schema and repository functions |
| `audit/` | Approvals, trip versions, history and execution traces |
| `data/` | Synthetic inventory, test cases and supplier documents |
| `prompts/` | Versioned prompts used by LLM calls |
| `tests/` | Automated acceptance and failure tests |
| `generated/` | Downloadable simulated trip summaries |

## Time-saving flexibility
This is a logical structure, not a requirement to create every file immediately. If the timebox is tight, combine closely related modules (for example budget and validation services) while keeping clear function boundaries. Do not create empty modules just to match the tree.
