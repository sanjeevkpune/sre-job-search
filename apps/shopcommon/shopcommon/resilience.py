"""Resilience patterns: retry with backoff + jitter, and a circuit breaker.

Retry rules (the ones that prevent retry storms):
  * only retry errors that can succeed on a second try (timeouts, connection errors, 5xx)
  * only retry operations that are safe to repeat (GET, or writes with an idempotency key)
  * cap attempts, back off exponentially, add random jitter so clients don't retry in lockstep
  * stop retrying when the circuit breaker is open

Circuit breaker states:
  CLOSED    calls flow; failures are counted in a sliding window
  OPEN      calls fail immediately for `reset_timeout` seconds (protects the dependency and us)
  HALF_OPEN one trial call is let through; success closes the circuit, failure re-opens it
"""
from __future__ import annotations

import logging
import random
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import TypeVar

from prometheus_client import Counter, Gauge

from .metrics import get_metrics

T = TypeVar("T")
log = logging.getLogger("resilience")

_reg = get_metrics().registry
BREAKER_STATE = Gauge("circuit_breaker_state", "0=closed 1=half_open 2=open", ["service", "dependency"], registry=_reg)
BREAKER_TRANSITIONS = Counter(
    "circuit_breaker_transitions_total", "State changes", ["service", "dependency", "to"], registry=_reg
)
RETRIES = Counter("retries_total", "Retry attempts made", ["service", "dependency"], registry=_reg)

CLOSED, HALF_OPEN, OPEN = "closed", "half_open", "open"
_STATE_VALUE = {CLOSED: 0, HALF_OPEN: 1, OPEN: 2}


class CircuitOpenError(Exception):
    """Raised instead of calling the dependency while the circuit is open."""


class CircuitBreaker:
    def __init__(self, service: str, dependency: str, failure_threshold: float = 0.5, window: int = 20,
                 min_calls: int = 10, reset_timeout: float = 10.0, clock: Callable[[], float] = time.monotonic):
        self.service, self.dependency = service, dependency
        self.failure_threshold, self.min_calls, self.reset_timeout = failure_threshold, min_calls, reset_timeout
        self._results: deque[bool] = deque(maxlen=window)  # True = failure
        self._state = CLOSED
        self._opened_at = 0.0
        self._trial_in_flight = False
        self._clock = clock
        self._lock = threading.Lock()
        BREAKER_STATE.labels(service, dependency).set(0)

    @property
    def state(self) -> str:
        with self._lock:
            self._maybe_half_open()
            return self._state

    def _set(self, state: str) -> None:
        if state != self._state:
            log.warning("circuit breaker state change",
                        extra={"dependency": self.dependency, "from": self._state, "to": state})
            self._state = state
            BREAKER_STATE.labels(self.service, self.dependency).set(_STATE_VALUE[state])
            BREAKER_TRANSITIONS.labels(self.service, self.dependency, state).inc()

    def _maybe_half_open(self) -> None:
        if self._state == OPEN and self._clock() - self._opened_at >= self.reset_timeout:
            self._set(HALF_OPEN)
            self._trial_in_flight = False

    def before_call(self) -> None:
        with self._lock:
            self._maybe_half_open()
            if self._state == OPEN:
                raise CircuitOpenError(f"circuit to {self.dependency} is open")
            if self._state == HALF_OPEN:
                if self._trial_in_flight:
                    raise CircuitOpenError(f"circuit to {self.dependency} is half-open, trial in progress")
                self._trial_in_flight = True

    def record(self, failed: bool) -> None:
        with self._lock:
            if self._state == HALF_OPEN:
                self._trial_in_flight = False
                if failed:
                    self._opened_at = self._clock()
                    self._set(OPEN)
                else:
                    self._results.clear()
                    self._set(CLOSED)
                return
            self._results.append(failed)
            if len(self._results) >= self.min_calls:
                ratio = sum(self._results) / len(self._results)
                if ratio >= self.failure_threshold:
                    self._opened_at = self._clock()
                    self._set(OPEN)

    def call(self, fn: Callable[[], T], is_failure: Callable[[BaseException], bool] = lambda e: True) -> T:
        self.before_call()
        try:
            result = fn()
        except BaseException as exc:
            self.record(is_failure(exc))
            raise
        self.record(False)
        return result


def backoff_delays(attempts: int, base: float = 0.1, cap: float = 2.0, rng: random.Random | None = None) -> list[float]:
    """'Full jitter' exponential backoff (AWS Architecture Blog): sleep = random(0, min(cap, base * 2^n))."""
    rng = rng or random.Random()
    return [rng.uniform(0, min(cap, base * 2 ** n)) for n in range(attempts - 1)]


def retry(fn: Callable[[], T], *, retryable: Callable[[BaseException], bool], attempts: int = 3,
          base: float = 0.1, cap: float = 2.0, service: str = "", dependency: str = "",
          start_by: float | None = None, sleep: Callable[[float], None] = time.sleep,
          clock: Callable[[], float] = time.monotonic) -> T:
    """Call fn, retrying retryable errors up to `attempts` times in total.

    start_by: deadline budget. Never start an attempt later than this many seconds after
    the first one, so the whole call (attempts x timeout + backoff) fits inside the
    caller's own timeout. Without it, retries keep working after the caller gave up.
    """
    delays = backoff_delays(attempts, base, cap)
    started = clock()
    for i in range(attempts):
        try:
            return fn()
        except BaseException as exc:
            if isinstance(exc, CircuitOpenError) or not retryable(exc) or i == attempts - 1:
                raise
            if start_by is not None and clock() - started + delays[i] > start_by:
                log.info("retry budget exhausted", extra={"dependency": dependency, "attempts": i + 1})
                raise
            RETRIES.labels(service, dependency).inc()
            log.info("retrying", extra={"dependency": dependency, "attempt": i + 2, "error": type(exc).__name__})
            sleep(delays[i])
    raise AssertionError("unreachable")
