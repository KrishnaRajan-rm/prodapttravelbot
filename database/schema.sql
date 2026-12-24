-- Durable SQLite schema for Trip Planner prototype

CREATE TABLE IF NOT EXISTS trips (
    trip_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    origin_city TEXT NOT NULL,
    destination_city TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    travellers INTEGER NOT NULL,
    budget_inr REAL NOT NULL,
    status TEXT NOT NULL,
    current_version INTEGER NOT NULL DEFAULT 0,
    raw_request TEXT NOT NULL,
    assumptions_json TEXT NOT NULL DEFAULT '[]',
    missing_info_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS preferences (
    preference_id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'user_request',
    created_at TEXT NOT NULL,
    FOREIGN KEY (trip_id) REFERENCES trips(trip_id)
);

CREATE TABLE IF NOT EXISTS trip_versions (
    version_id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    status TEXT NOT NULL,
    itinerary_json TEXT NOT NULL,
    budget_json TEXT NOT NULL,
    validation_json TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(trip_id, version_number),
    FOREIGN KEY (trip_id) REFERENCES trips(trip_id)
);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    booking_id TEXT NOT NULL,
    booking_type TEXT NOT NULL,
    title TEXT NOT NULL,
    date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    location TEXT NOT NULL,
    status TEXT NOT NULL,
    depends_on_json TEXT NOT NULL DEFAULT '[]',
    changeable INTEGER NOT NULL DEFAULT 1,
    source_record_id TEXT NOT NULL,
    cost_inr REAL NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (trip_id) REFERENCES trips(trip_id)
);

CREATE TABLE IF NOT EXISTS change_history (
    change_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL,
    trigger_type TEXT NOT NULL,
    trigger_text TEXT NOT NULL,
    version_before INTEGER NOT NULL,
    version_after INTEGER,
    affected_bookings_json TEXT NOT NULL,
    options_offered_json TEXT NOT NULL,
    recommended_option_id TEXT NOT NULL DEFAULT '',
    customer_decisions_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (trip_id) REFERENCES trips(trip_id)
);

CREATE TABLE IF NOT EXISTS approvals (
    approval_id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id TEXT NOT NULL,
    change_id TEXT,
    item_id TEXT NOT NULL,
    decision TEXT NOT NULL,
    customer_note TEXT NOT NULL DEFAULT '',
    decided_at TEXT NOT NULL,
    FOREIGN KEY (trip_id) REFERENCES trips(trip_id)
);

CREATE TABLE IF NOT EXISTS execution_traces (
    trace_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    trip_id TEXT,
    workflow_name TEXT NOT NULL,
    step_name TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'deterministic',
    model TEXT NOT NULL DEFAULT 'python',
    prompt_version TEXT NOT NULL DEFAULT 'n/a',
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    status TEXT NOT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    error_message TEXT NOT NULL DEFAULT '',
    input_tokens INTEGER,
    output_tokens INTEGER,
    total_tokens INTEGER,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS supplier_terms (
    document_id TEXT PRIMARY KEY,
    supplier TEXT NOT NULL,
    version TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    filename TEXT NOT NULL,
    content TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS term_chunks (
    chunk_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    supplier TEXT NOT NULL,
    version TEXT NOT NULL,
    clause_id TEXT NOT NULL,
    clause_title TEXT NOT NULL,
    text TEXT NOT NULL,
    FOREIGN KEY (document_id) REFERENCES supplier_terms(document_id)
);
