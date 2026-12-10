"""Client-side pacing and quota-aware 429 handling for hosted AI providers.

Free API tiers allow only a handful of requests per minute and per day. Spacing
calls out here keeps a generation run from tripping the per-minute limit, and
recognising a used-up daily quota lets a call fail with a clear message instead
of retrying for minutes.
"""
from __future__ import annotations

import re
import threading
import time


class Throttle:
    """Process-wide minimum gap between calls. Thread safe."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_at = 0.0

    def wait(self, min_interval: float) -> None:
        if min_interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            delay = self._next_at - now
            self._next_at = max(now, self._next_at) + min_interval
        if delay > 0:
            time.sleep(delay)

    def reset(self) -> None:  # test helper
        with self._lock:
            self._next_at = 0.0


chat_throttle = Throttle()
embedding_throttle = Throttle()

_DAILY = re.compile(r"per\s*day|perday|requestsperday|daily", re.I)
_RETRY_DELAY = re.compile(r"retry(?:Delay)?\D{0,12}?(\d+(?:\.\d+)?)\s*s", re.I)


def is_daily_quota(body_text: str) -> bool:
    """True when a 429 says the per-DAY quota is used up (waiting a minute will not help)."""
    return bool(_DAILY.search(body_text or ""))


def retry_delay_seconds(body_text: str, header_value: str = "", cap: float = 65.0) -> float | None:
    """Seconds the provider asked us to wait (Retry-After header or Gemini's retryDelay)."""
    if header_value and header_value.strip().isdigit():
        return min(float(header_value), cap)
    match = _RETRY_DELAY.search(body_text or "")
    if match:
        return min(float(match.group(1)) + 1.0, cap)
    return None
