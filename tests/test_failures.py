"""Acceptance tests for LLM provider failure, bounded retry, fallback, and tracing (TC07)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from audit.trace_manager import TraceManager
from config.settings import Settings
from database.repository import TripRepository
from services.llm_provider import LLMProvider


class TestProviderFailures(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = TripRepository(Path(self.tmp.name) / "test.db")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_tc07_gemini_fails_falls_back_to_openrouter_and_traces(self) -> None:
        settings = Settings(
            gemini_api_key="dummy-gemini-key",
            gemini_primary_model="gemini-3.5-flash-lite",
            gemini_fallback_models=["gemini-2.5-flash"],
            openrouter_api_key="dummy-or-key",
            openrouter_fallback_models=["google/gemma-3-27b-it:free"],
            llm_max_retries=1,
            llm_enable_openrouter_fallback=True,
        )
        provider = LLMProvider(settings)
        tracer = TraceManager(self.repo)
        run_id = tracer.new_run_id("FAILTEST")

        with patch.object(provider, "_call_gemini", side_effect=TimeoutError("429 Rate Limit / Timeout")), \
             patch.object(provider, "discover_openrouter_free_models", return_value=["google/gemma-3-27b-it:free"]), \
             patch.object(provider, "_call_openrouter", return_value=('{"ok": true}', {"input_tokens": 21, "output_tokens": 7, "total_tokens": 28})):
            resp = provider.generate("sys", "usr", prompt_version="test-v1")

        self.assertTrue(resp.ok)
        self.assertTrue(resp.used_fallback)
        self.assertEqual(resp.provider, "openrouter")
        self.assertEqual(resp.model, "google/gemma-3-27b-it:free")
        # 2 retries on primary + 2 retries on gemini fallback = 4 failed attempts, then 1 success
        self.assertEqual(len(resp.attempts), 5)

        tracer.record_llm_attempts(run_id, "failure_test", "test_step", resp)
        traces = self.repo.get_traces(run_id=run_id)
        self.assertEqual(len(traces), 5)
        self.assertEqual(traces[0]["status"], "failed")
        self.assertIn("Rate Limit", traces[0]["error_message"])
        self.assertEqual(traces[-1]["status"], "success")
        self.assertEqual(traces[-1]["total_tokens"], 28)

    def test_all_providers_fail_no_fabricated_success(self) -> None:
        settings = Settings(
            gemini_api_key="dummy-gemini-key",
            gemini_primary_model="gemini-3.5-flash-lite",
            gemini_fallback_models=[],
            openrouter_api_key="dummy-or-key",
            openrouter_fallback_models=["google/gemma-3-27b-it:free"],
            llm_max_retries=0,
        )
        provider = LLMProvider(settings)
        with patch.object(provider, "_call_gemini", side_effect=RuntimeError("503 Unavailable")), \
             patch.object(provider, "discover_openrouter_free_models", return_value=["google/gemma-3-27b-it:free"]), \
             patch.object(provider, "_call_openrouter", side_effect=RuntimeError("OpenRouter down")):
            resp = provider.generate("sys", "usr", prompt_version="test-v1")

        self.assertFalse(resp.ok)
        self.assertEqual(resp.provider, "deterministic")
        self.assertIsNone(resp.total_tokens)
        self.assertIn("All LLM provider attempts failed", resp.error)


if __name__ == "__main__":
    unittest.main()
