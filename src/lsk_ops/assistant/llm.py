"""LLM access with cost/latency tracking (Module 7).

LLM_PROVIDER=vertex -> Gemini on Vertex AI through the Google Gen AI SDK (`google-genai`), using
the Cloud Run service account (no API key in code). LLM_PROVIDER=none -> deterministic extractive
fallback, so the demo runs offline and in CI.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from lsk_ops.config import get_settings
from lsk_ops.logging_setup import get_logger, log_event

log = get_logger("lsk-llm")


@dataclass
class LLMUsage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: list[float] = field(default_factory=list)

    def as_dict(self) -> dict:
        lat = sorted(self.latency_ms)
        p95 = lat[int(0.95 * (len(lat) - 1))] if lat else 0.0
        return {
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "p95_latency_ms": round(p95, 1),
        }


usage = LLMUsage()


def enabled() -> bool:
    return get_settings().llm_provider == "vertex"


def generate_json(system: str, user: str, temperature: float = 0.1) -> dict | None:
    """Call the LLM in JSON mode. Returns None when no provider is configured or on failure."""
    s = get_settings()
    if not enabled():
        return None
    try:
        from google import genai
        from google.genai import types
    except ImportError:
        log_event(log, "google-genai not installed; falling back")
        return None
    start = time.perf_counter()
    try:
        client = genai.Client(vertexai=True, project=s.gcp_project, location=s.gcp_region)
        resp = client.models.generate_content(
            model=s.llm_model,
            contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=temperature,
                response_mime_type="application/json",
                max_output_tokens=800,
            ),
        )
        data = json.loads(resp.text)
    except Exception as exc:  # noqa: BLE001 - any provider error falls back safely
        log_event(log, "llm call failed", error=str(exc))
        return None
    finally:
        usage.calls += 1
        usage.latency_ms.append((time.perf_counter() - start) * 1000)
    meta = getattr(resp, "usage_metadata", None)
    if meta is not None:
        usage.input_tokens += getattr(meta, "prompt_token_count", 0) or 0
        usage.output_tokens += getattr(meta, "candidates_token_count", 0) or 0
    return data
