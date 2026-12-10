"""Free-tier protection: pacing, quota-aware 429 handling, fewer spare questions."""
from __future__ import annotations

import pytest

from app.ai import pacing
from app.ai.provider import LLMError, OpenAIProvider
from app.core.config import settings


def test_daily_quota_and_retry_delay_parsing():
    body = '{"error":{"message":"Quota exceeded for metric ... PerDay","status":"RESOURCE_EXHAUSTED"}}'
    assert pacing.is_daily_quota(body)
    assert not pacing.is_daily_quota('{"error":{"message":"Rate limit, per minute"}}')
    assert pacing.retry_delay_seconds('"retryDelay": "34s"') == 35.0
    assert pacing.retry_delay_seconds("", "12") == 12.0
    assert pacing.retry_delay_seconds("", "9999") == 65.0
    assert pacing.retry_delay_seconds("nothing here") is None


def test_throttle_spaces_calls(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(pacing.time, "sleep", lambda s: slept.append(s))
    t = pacing.Throttle()
    t.wait(5)
    t.wait(5)
    t.wait(5)
    assert slept[0] > 0 and slept[0] <= 5 and len(slept) == 2
    t.wait(0)  # no pacing when disabled


def test_free_tier_defaults(monkeypatch):
    monkeypatch.setattr(settings, "AI_FREE_TIER", True)
    assert settings.ai_min_interval == 7.0
    assert settings.embedding_min_interval == 0.7
    assert settings.embedding_batch_size == 100
    assert settings.extra_candidates(15) == 0
    monkeypatch.setattr(settings, "AI_FREE_TIER", False)
    assert settings.ai_min_interval == 0.0
    assert settings.extra_candidates(15) == 5


class _Resp:
    def __init__(self, status, text="", headers=None):
        self.status_code, self.text, self.headers = status, text, headers or {}

    def json(self):
        return {"choices": [{"message": {"content": "{}"}}]}


def _client(responses, calls):
    class C:
        def __init__(self, *a, **k): ...
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, *a, **k):
            calls.append(1)
            return responses.pop(0)
    return C


def test_daily_quota_fails_fast_without_retrying(monkeypatch):
    from app.ai import provider as mod

    monkeypatch.setattr(settings, "LLM_API_KEY", "k")
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    calls: list[int] = []
    monkeypatch.setattr(mod.httpx, "Client", _client([_Resp(429, "RequestsPerDay exceeded")], calls))
    with pytest.raises(LLMError) as err:
        OpenAIProvider()._chat("s", "u")
    assert len(calls) == 1
    assert "daily" in str(err.value).lower()


def test_per_minute_429_waits_as_asked_then_succeeds(monkeypatch):
    from app.ai import provider as mod

    monkeypatch.setattr(settings, "LLM_API_KEY", "k")
    slept: list[float] = []
    monkeypatch.setattr(mod.time, "sleep", lambda s: slept.append(s))
    calls: list[int] = []
    monkeypatch.setattr(
        mod.httpx, "Client",
        _client([_Resp(429, '{"retryDelay": "30s"}'), _Resp(200)], calls),
    )
    assert OpenAIProvider()._chat("s", "u") == "{}"
    assert len(calls) == 2 and slept == [31.0]
