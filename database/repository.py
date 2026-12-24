"""SQLite repository for trips, versions, bookings, approvals, history, traces, and terms."""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Iterator

from database.connection import get_connection, init_db

IST = timezone(timedelta(hours=5, minutes=30))


def now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


class TripRepository:
    """Persistence layer backed by SQLite."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = init_db(db_path)

    @contextmanager
    def _conn(self) -> Iterator[Any]:
        conn = get_connection(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    # ---- Trips & Versions ----
    def create_trip(
        self,
        trip_id: str,
        title: str,
        origin_city: str,
        destination_city: str,
        start_date: str,
        end_date: str,
        travellers: int,
        budget_inr: float,
        raw_request: str,
        assumptions: list[str],
        missing_info: list[str],
        preferences: dict[str, Any],
        status: str = "proposed",
    ) -> None:
        ts = now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO trips (
                    trip_id, title, origin_city, destination_city, start_date, end_date,
                    travellers, budget_inr, status, current_version, raw_request,
                    assumptions_json, missing_info_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
                """,
                (
                    trip_id,
                    title,
                    origin_city,
                    destination_city,
                    start_date,
                    end_date,
                    travellers,
                    budget_inr,
                    status,
                    raw_request,
                    json.dumps(assumptions),
                    json.dumps(missing_info),
                    ts,
                    ts,
                ),
            )
            for k, v in preferences.items():
                val_str = json.dumps(v) if isinstance(v, (list, dict)) else str(v)
                conn.execute(
                    "INSERT INTO preferences (trip_id, key, value, source, created_at) VALUES (?, ?, ?, 'user_request', ?)",
                    (trip_id, k, val_str, ts),
                )
            conn.commit()

    def save_version(
        self,
        trip_id: str,
        version_number: int,
        status: str,
        itinerary: dict[str, Any],
        budget: dict[str, Any],
        validation: dict[str, Any],
        bookings: list[dict[str, Any]],
        notes: str = "",
        make_current: bool = False,
    ) -> None:
        ts = now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO trip_versions (
                    trip_id, version_number, status, itinerary_json, budget_json, validation_json, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trip_id,
                    version_number,
                    status,
                    json.dumps(itinerary),
                    json.dumps(budget),
                    json.dumps(validation),
                    notes,
                    ts,
                ),
            )
            for b in bookings:
                conn.execute(
                    """
                    INSERT INTO bookings (
                        trip_id, version_number, booking_id, booking_type, title, date,
                        start_time, end_time, location, status, depends_on_json, changeable,
                        source_record_id, cost_inr, details_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        trip_id,
                        version_number,
                        b["booking_id"],
                        b["booking_type"],
                        b["title"],
                        b["date"],
                        b["start_time"],
                        b["end_time"],
                        b["location"],
                        b["status"],
                        json.dumps(b.get("depends_on", [])),
                        1 if b.get("changeable", True) else 0,
                        b["source_record_id"],
                        float(b.get("cost_inr", 0)),
                        json.dumps(b.get("details", {})),
                    ),
                )
            if make_current:
                conn.execute(
                    "UPDATE trips SET current_version = ?, status = ?, updated_at = ? WHERE trip_id = ?",
                    (version_number, status, ts, trip_id),
                )
            conn.commit()

    def get_next_version_number(self, trip_id: str) -> int:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version_number), 0) AS max_v FROM trip_versions WHERE trip_id = ?",
                (trip_id,),
            ).fetchone()
            return int(row["max_v"]) + 1

    def list_trips(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM trips ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def get_trip(self, trip_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM trips WHERE trip_id = ?", (trip_id,)).fetchone()
            if not row:
                return None
            data = dict(row)
            data["assumptions"] = json.loads(data.pop("assumptions_json"))
            data["missing_info"] = json.loads(data.pop("missing_info_json"))
            prefs = conn.execute(
                "SELECT key, value, source, created_at FROM preferences WHERE trip_id = ?",
                (trip_id,),
            ).fetchall()
            data["preferences"] = [dict(p) for p in prefs]
            return data

    def get_trip_version(self, trip_id: str, version_number: int | None = None) -> dict[str, Any] | None:
        with self._conn() as conn:
            if version_number is None:
                trip = conn.execute("SELECT current_version FROM trips WHERE trip_id = ?", (trip_id,)).fetchone()
                if not trip:
                    return None
                version_number = int(trip["current_version"])
                if version_number == 0:
                    row = conn.execute(
                        "SELECT * FROM trip_versions WHERE trip_id = ? ORDER BY version_number DESC LIMIT 1",
                        (trip_id,),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT * FROM trip_versions WHERE trip_id = ? AND version_number = ?",
                        (trip_id, version_number),
                    ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM trip_versions WHERE trip_id = ? AND version_number = ?",
                    (trip_id, version_number),
                ).fetchone()
            if not row:
                return None
            ver = dict(row)
            ver["itinerary"] = json.loads(ver.pop("itinerary_json"))
            ver["budget"] = json.loads(ver.pop("budget_json"))
            ver["validation"] = json.loads(ver.pop("validation_json"))
            b_rows = conn.execute(
                "SELECT * FROM bookings WHERE trip_id = ? AND version_number = ? ORDER BY id ASC",
                (trip_id, ver["version_number"]),
            ).fetchall()
            bookings: list[dict[str, Any]] = []
            for b in b_rows:
                bd = dict(b)
                bd["depends_on"] = json.loads(bd.pop("depends_on_json"))
                bd["changeable"] = bool(bd["changeable"])
                bd["details"] = json.loads(bd.pop("details_json"))
                bookings.append(bd)
            ver["bookings"] = bookings
            return ver

    def list_trip_versions(self, trip_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT version_id, trip_id, version_number, status, notes, created_at FROM trip_versions WHERE trip_id = ? ORDER BY version_number ASC",
                (trip_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- Approvals & Change History ----
    def record_approval(
        self,
        trip_id: str,
        item_id: str,
        decision: str,
        change_id: str | None = None,
        customer_note: str = "",
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO approvals (trip_id, change_id, item_id, decision, customer_note, decided_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (trip_id, change_id, item_id, decision, customer_note, now_iso()),
            )
            conn.commit()

    def get_approvals(self, trip_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM approvals WHERE trip_id = ? ORDER BY approval_id ASC",
                (trip_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def save_change_proposal(
        self,
        change_id: str,
        trip_id: str,
        trigger_type: str,
        trigger_text: str,
        version_before: int,
        affected_bookings: list[dict[str, Any]],
        options_offered: list[dict[str, Any]],
        recommended_option_id: str,
    ) -> None:
        ts = now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO change_history (
                    change_id, trip_id, trigger_type, trigger_text, version_before, version_after,
                    affected_bookings_json, options_offered_json, recommended_option_id,
                    customer_decisions_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, '{}', 'pending_approval', ?, ?)
                """,
                (
                    change_id,
                    trip_id,
                    trigger_type,
                    trigger_text,
                    version_before,
                    json.dumps(affected_bookings),
                    json.dumps(options_offered),
                    recommended_option_id,
                    ts,
                    ts,
                ),
            )
            conn.commit()

    def finalize_change_proposal(
        self,
        change_id: str,
        version_after: int | None,
        customer_decisions: dict[str, Any],
        status: str,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE change_history
                SET version_after = ?, customer_decisions_json = ?, status = ?, updated_at = ?
                WHERE change_id = ?
                """,
                (version_after, json.dumps(customer_decisions), status, now_iso(), change_id),
            )
            conn.commit()

    def get_change_history(self, trip_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM change_history WHERE trip_id = ? ORDER BY created_at ASC",
                (trip_id,),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["affected_bookings"] = json.loads(d.pop("affected_bookings_json"))
                d["options_offered"] = json.loads(d.pop("options_offered_json"))
                d["customer_decisions"] = json.loads(d.pop("customer_decisions_json"))
                out.append(d)
            return out

    # ---- Execution Traces ----
    def add_trace(
        self,
        run_id: str,
        workflow_name: str,
        step_name: str,
        started_at: str,
        ended_at: str,
        duration_ms: float,
        status: str,
        trip_id: str | None = None,
        provider: str = "deterministic",
        model: str = "python",
        prompt_version: str = "n/a",
        retry_count: int = 0,
        error_message: str = "",
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        total_tokens: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO execution_traces (
                    run_id, trip_id, workflow_name, step_name, provider, model, prompt_version,
                    started_at, ended_at, duration_ms, status, retry_count, error_message,
                    input_tokens, output_tokens, total_tokens, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    trip_id,
                    workflow_name,
                    step_name,
                    provider,
                    model,
                    prompt_version,
                    started_at,
                    ended_at,
                    round(duration_ms, 2),
                    status,
                    retry_count,
                    error_message,
                    input_tokens,
                    output_tokens,
                    total_tokens,
                    json.dumps(metadata or {}),
                ),
            )
            conn.commit()

    def get_traces(self, trip_id: str | None = None, run_id: str | None = None) -> list[dict[str, Any]]:
        with self._conn() as conn:
            if run_id:
                rows = conn.execute(
                    "SELECT * FROM execution_traces WHERE run_id = ? ORDER BY trace_id ASC",
                    (run_id,),
                ).fetchall()
            elif trip_id:
                rows = conn.execute(
                    "SELECT * FROM execution_traces WHERE trip_id = ? ORDER BY trace_id ASC",
                    (trip_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM execution_traces ORDER BY trace_id DESC LIMIT 200"
                ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["metadata"] = json.loads(d.pop("metadata_json"))
                out.append(d)
            return out

    # ---- Supplier Terms ----
    def upsert_supplier_term(
        self,
        document_id: str,
        supplier: str,
        version: str,
        effective_date: str,
        filename: str,
        content: str,
        chunks: list[dict[str, str]],
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO supplier_terms (
                    document_id, supplier, version, effective_date, filename, content, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (document_id, supplier, version, effective_date, filename, content, now_iso()),
            )
            conn.execute("DELETE FROM term_chunks WHERE document_id = ?", (document_id,))
            for c in chunks:
                conn.execute(
                    """
                    INSERT INTO term_chunks (
                        chunk_id, document_id, supplier, version, clause_id, clause_title, text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        c["chunk_id"],
                        document_id,
                        supplier,
                        version,
                        c["clause_id"],
                        c["clause_title"],
                        c["text"],
                    ),
                )
            conn.commit()

    def get_all_term_chunks(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM term_chunks ORDER BY chunk_id ASC").fetchall()
            return [dict(r) for r in rows]
