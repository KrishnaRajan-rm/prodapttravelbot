"""Execution trace recorder for agent steps, LLM calls, retries, and failures."""
from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from typing import Any, Iterator

from database.repository import TripRepository
from services.llm_provider import LLMResponse

IST = timezone(timedelta(hours=5, minutes=30))


def _now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


class TraceManager:
    """Persists step-level and LLM-attempt traces to SQLite."""

    def __init__(self, repo: TripRepository) -> None:
        self.repo = repo

    @staticmethod
    def new_run_id(prefix: str = "RUN") -> str:
        return f"{prefix}_{uuid.uuid4().hex[:10].upper()}"

    @contextmanager
    def trace_step(
        self,
        run_id: str,
        workflow_name: str,
        step_name: str,
        trip_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Iterator[dict[str, Any]]:
        started = _now_iso()
        t0 = time.perf_counter()
        ctx: dict[str, Any] = {
            "provider": "deterministic",
            "model": "python",
            "prompt_version": "n/a",
            "retry_count": 0,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "status": "success",
            "error_message": "",
            "metadata": dict(metadata or {}),
        }
        try:
            yield ctx
        except Exception as exc:
            ctx["status"] = "failed"
            ctx["error_message"] = str(exc)[:300]
            raise
        finally:
            elapsed = (time.perf_counter() - t0) * 1000.0
            self.repo.add_trace(
                run_id=run_id,
                trip_id=trip_id,
                workflow_name=workflow_name,
                step_name=step_name,
                started_at=started,
                ended_at=_now_iso(),
                duration_ms=elapsed,
                status=ctx["status"],
                trip_id_unused=None,  # wait - remove invalid kwarg!
            ) if False else self.repo.add_trace(
                run_id=run_id,
                trip_id=trip_id,
                workflow_name=workflow_name,
                step_name=step_name,
                started_at=started,
                ended_at=_now_iso(),
                duration_ms=elapsed,
                status=ctx["status"],
                provider=ctx["provider"],
                model=ctx["model"],
                prompt_version=ctx["prompt_version"],
                retry_count=ctx["retry_count"],
                error_message=ctx["error_message"],
                input_tokens=ctx["input_tokens"],
                output_tokens=ctx["output_tokens"],
                total_tokens=ctx["total_tokens"],
                metadata=ctx["metadata"],
            )

    def record_llm_attempts(
        self,
        run_id: str,
        workflow_name: str,
        step_name: str,
        llm_resp: LLMResponse,
        trip_id: str | None = None,
    ) -> None:
        """Persist each provider attempt (including timeouts/rate-limits/fallbacks) to trace."""
        if not llm_resp.attempts:
            ts = _now_iso()
            self.repo.add_trace(
                run_id=run_id,
                trip_id=trip_id,
                workflow_name=workflow_name,
                step_name=f"{step_name}_llm",
                started_at=ts,
                ended_at=ts,
                duration_ms=llm_resp.duration_ms,
                status="fallback_deterministic" if not llm_resp.ok else "success",
                provider=llm_resp.provider,
                model=llm_resp.model,
                prompt_version=llm_resp.prompt_version,
                retry_count=0,
                error_message=llm_resp.error,
                input_tokens=llm_resp.input_tokens,
                output_tokens=llm_resp.output_tokens,
                total_tokens=llm_resp.total_tokens,
                metadata={"used_fallback": llm_resp.used_fallback},
            )
            return

        for att in llm_resp.attempts:
            self.repo.add_trace(
                run_id=run_id,
                trip_id=trip_id,
                workflow_name=workflow_name,
                step_name=f"{step_name}_llm_attempt",
                started_at=att.started_at,
                ended_at=att.ended_at,
                duration_ms=att.duration_ms,
                status=att.status,
                provider=att.provider,
                model=att.model,
                prompt_version=llm_resp.prompt_version,
                retry_count=att.retry_number,
                error_message=att.error,
                input_tokens=att.input_tokens,
                output_tokens=att.output_tokens,
                total_tokens=att.total_tokens,
                metadata={"used_fallback": llm_resp.used_fallback},
            )
