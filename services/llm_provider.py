"""LLM provider abstraction with Gemini primary, OpenRouter free fallback, bounded retries, and trace metadata."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Any

import httpx

from config.settings import Settings, get_settings

IST = timezone(timedelta(hours=5, minutes=30))
_OPENROUTER_FREE_CACHE: dict[str, Any] = {"models": None, "fetched_at": 0.0}


def _now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


@dataclass
class AttemptRecord:
    provider: str
    model: str
    started_at: str
    ended_at: str
    duration_ms: float
    status: str
    retry_number: int
    error: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


@dataclass
class LLMResponse:
    ok: bool
    text: str
    provider: str
    model: str
    prompt_version: str
    duration_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    error: str = ""
    attempts: list[AttemptRecord] = field(default_factory=list)
    used_fallback: bool = False


class LLMProvider:
    """Resilient multi-provider client (Gemini -> Gemini fallbacks -> OpenRouter free models)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def verify_gemini_models(self) -> dict[str, Any]:
        """Verify configured Gemini primary/fallback models against Gemini API if key is set."""
        if not self.settings.gemini_api_key:
            return {"configured": False, "available_models": [], "primary_supported": False}
        url = "https://generativelanguage.googleapis.com/v1beta/models"
        try:
            with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                resp = client.get(url, params={"key": self.settings.gemini_api_key})
                resp.raise_for_status()
                payload = resp.json()
                names = [m.get("name", "").replace("models/", "") for m in payload.get("models", [])]
                return {
                    "configured": True,
                    "available_models": names,
                    "primary_supported": self.settings.gemini_primary_model in names,
                }
        except Exception as exc:
            return {"configured": True, "available_models": [], "primary_supported": False, "error": str(exc)}

    def discover_openrouter_free_models(self, force_refresh: bool = False) -> list[str]:
        """Discover currently available free text-generation models on OpenRouter, cached for 10 min."""
        now = time.time()
        if (
            not force_refresh
            and _OPENROUTER_FREE_CACHE["models"] is not None
            and (now - _OPENROUTER_FREE_CACHE["fetched_at"]) < 600
        ):
            return list(_OPENROUTER_FREE_CACHE["models"])

        if not self.settings.openrouter_api_key:
            return list(self.settings.openrouter_fallback_models)

        try:
            with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                resp = client.get(
                    "https://openrouter.ai/api/v1/models",
                    headers={"Authorization": f"Bearer {self.settings.openrouter_api_key}"},
                )
                resp.raise_for_status()
                data = resp.json().get("data", [])
                free_ids: list[str] = []
                for m in data:
                    mid = m.get("id", "")
                    pricing = m.get("pricing", {}) or {}
                    prompt_p = str(pricing.get("prompt", "1"))
                    comp_p = str(pricing.get("completion", "1"))
                    is_free = (prompt_p in ("0", "0.0", "0.00") and comp_p in ("0", "0.0", "0.00")) or mid.endswith(":free")
                    arch = m.get("architecture", {}) or {}
                    modality = str(arch.get("modality", "text->text"))
                    if is_free and "text" in modality:
                        free_ids.append(mid)
                if free_ids:
                    # Prefer configured fallbacks if present, then discovered free models
                    ordered = [m for m in self.settings.openrouter_fallback_models if m in free_ids]
                    for m in free_ids:
                        if m not in ordered:
                            ordered.append(m)
                    _OPENROUTER_FREE_CACHE["models"] = ordered[:5]
                    _OPENROUTER_FREE_CACHE["fetched_at"] = now
                    return list(_OPENROUTER_FREE_CACHE["models"])
        except Exception:
            pass
        return list(self.settings.openrouter_fallback_models)

    def _call_gemini(self, model: str, system_prompt: str, user_prompt: str, json_mode: bool) -> tuple[str, dict[str, int | None]]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"

        with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
            resp = client.post(url, params={"key": self.settings.gemini_api_key}, json=body)
            resp.raise_for_status()
            data = resp.json()

        candidates = data.get("candidates", [])
        if not candidates:
            raise ValueError(f"Gemini returned no candidates: {json.dumps(data)[:200]}")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise ValueError("Gemini returned empty text")

        usage = data.get("usageMetadata", {}) or {}
        tokens = {
            "input_tokens": usage.get("promptTokenCount"),
            "output_tokens": usage.get("candidatesTokenCount"),
            "total_tokens": usage.get("totalTokenCount"),
        }
        return text, tokens

    def _call_openrouter(self, model: str, system_prompt: str, user_prompt: str) -> tuple[str, dict[str, int | None]]:
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:8501",
            "X-Title": "TripPlannerPrototype",
        }
        body = {
            "model": model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
            resp = client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()

        choices = data.get("choices", [])
        if not choices:
            raise ValueError("OpenRouter returned no choices")
        text = choices[0].get("message", {}).get("content", "").strip()
        if not text:
            raise ValueError("OpenRouter returned empty content")
        usage = data.get("usage", {}) or {}
        tokens = {
            "input_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
        }
        return text, tokens

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        prompt_version: str = "v1.0",
        json_mode: bool = False,
    ) -> LLMResponse:
        """Attempt primary provider with bounded retries, then configured fallbacks."""
        attempts: list[AttemptRecord] = []
        candidates: list[tuple[str, str]] = []

        if self.settings.llm_primary_provider == "gemini" and self.settings.gemini_api_key:
            candidates.append(("gemini", self.settings.gemini_primary_model))
            for fb in self.settings.gemini_fallback_models:
                if fb != self.settings.gemini_primary_model:
                    candidates.append(("gemini", fb))

        if (
            self.settings.llm_enable_openrouter_fallback or self.settings.llm_primary_provider == "openrouter"
        ) and self.settings.openrouter_api_key:
            for m in self.discover_openrouter_free_models():
                candidates.append(("openrouter", m))

        if not candidates:
            return LLMResponse(
                ok=False,
                text="",
                provider="deterministic",
                model="rule-engine",
                prompt_version=prompt_version,
                duration_ms=0.0,
                error="No LLM API keys configured (GEMINI_API_KEY / OPENROUTER_API_KEY missing); running deterministic mode.",
                attempts=[],
                used_fallback=False,
            )

        max_retries = max(0, self.settings.llm_max_retries)
        first_candidate = candidates[0]

        for provider, model in candidates:
            for retry_num in range(max_retries + 1):
                started_at = _now_iso()
                t0 = time.perf_counter()
                try:
                    if provider == "gemini":
                        text, tokens = self._call_gemini(model, system_prompt, user_prompt, json_mode)
                    else:
                        text, tokens = self._call_openrouter(model, system_prompt, user_prompt)
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    ended_at = _now_iso()
                    rec = AttemptRecord(
                        provider=provider,
                        model=model,
                        started_at=started_at,
                        ended_at=ended_at,
                        duration_ms=round(elapsed_ms, 2),
                        status="success",
                        retry_number=retry_num,
                        input_tokens=tokens["input_tokens"],
                        output_tokens=tokens["output_tokens"],
                        total_tokens=tokens["total_tokens"],
                    )
                    attempts.append(rec)
                    return LLMResponse(
                        ok=True,
                        text=text,
                        provider=provider,
                        model=model,
                        prompt_version=prompt_version,
                        duration_ms=round(elapsed_ms, 2),
                        input_tokens=tokens["input_tokens"],
                        output_tokens=tokens["output_tokens"],
                        total_tokens=tokens["total_tokens"],
                        attempts=attempts,
                        used_fallback=(provider, model) != first_candidate or retry_num > 0,
                    )
                except Exception as exc:
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    ended_at = _now_iso()
                    attempts.append(
                        AttemptRecord(
                            provider=provider,
                            model=model,
                            started_at=started_at,
                            ended_at=ended_at,
                            duration_ms=round(elapsed_ms, 2),
                            status="failed",
                            retry_number=retry_num,
                            error=str(exc)[:300],
                        )
                    )
                    # Don't retry 404/400 invalid model errors on the same model
                    if "404" in str(exc) or "400" in str(exc):
                        break

        total_ms = sum(a.duration_ms for a in attempts)
        last_err = attempts[-1].error if attempts else "Unknown LLM error"
        return LLMResponse(
            ok=False,
            text="",
            provider="deterministic",
            model="fallback-after-failure",
            prompt_version=prompt_version,
            duration_ms=round(total_ms, 2),
            error=f"All LLM provider attempts failed: {last_err}",
            attempts=attempts,
            used_fallback=True,
        )
