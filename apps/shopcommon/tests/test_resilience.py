import random

import pytest
from shopcommon.resilience import CircuitBreaker, CircuitOpenError, backoff_delays, retry


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_backoff_is_capped_and_jittered():
    delays = backoff_delays(6, base=0.1, cap=0.5, rng=random.Random(1))
    assert len(delays) == 5
    assert all(0 <= d <= min(0.5, 0.1 * 2 ** i) for i, d in enumerate(delays))
    assert len(set(delays)) > 1


def test_retry_stops_on_non_retryable():
    calls = []

    def fn():
        calls.append(1)
        raise ValueError("bad input")

    with pytest.raises(ValueError):
        retry(fn, retryable=lambda e: isinstance(e, TimeoutError), attempts=5, sleep=lambda s: None)
    assert len(calls) == 1


def test_retry_succeeds_after_transient_errors():
    calls = []

    def fn():
        calls.append(1)
        if len(calls) < 3:
            raise TimeoutError()
        return "ok"

    assert retry(fn, retryable=lambda e: True, attempts=3, sleep=lambda s: None) == "ok"


def test_breaker_lifecycle():
    clock = Clock()
    b = CircuitBreaker("t", "dep-lifecycle", min_calls=4, window=4, reset_timeout=10, clock=clock)
    for failed in (False, True, True, False):
        b.record(failed)
    assert b.state == "open"  # 2/4 = 50% >= threshold
    with pytest.raises(CircuitOpenError):
        b.before_call()
    clock.t = 10
    assert b.state == "half_open"
    b.before_call()  # the single trial call
    with pytest.raises(CircuitOpenError):
        b.before_call()  # second concurrent trial is rejected
    b.record(False)
    assert b.state == "closed"


def test_half_open_failure_reopens():
    clock = Clock()
    b = CircuitBreaker("t", "dep-reopen", min_calls=2, window=2, reset_timeout=5, clock=clock)
    b.record(True)
    b.record(True)
    clock.t = 5
    b.before_call()
    b.record(True)
    assert b.state == "open"
    clock.t = 9
    assert b.state == "open"


def test_breaker_needs_min_calls():
    b = CircuitBreaker("t", "dep-min", min_calls=10)
    for _ in range(9):
        b.record(True)
    assert b.state == "closed"


def test_retry_respects_start_by_budget():
    clock = Clock()
    calls = []

    def fn():
        calls.append(clock.t)
        clock.t += 1.0  # each attempt "times out" after 1 s
        raise TimeoutError()

    with pytest.raises(TimeoutError):
        retry(fn, retryable=lambda e: True, attempts=5, base=0.0, start_by=1.5, sleep=lambda s: None, clock=clock)
    assert calls == [0.0, 1.0]  # a third attempt would start at 2.0 > 1.5
