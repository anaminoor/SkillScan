"""The per-client sliding window, on a clock the test moves."""
from backend import ratelimit
from backend.ratelimit import RateLimiter


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_a_client_gets_its_limit_per_window_then_waits():
    clock = Clock()
    limiter = RateLimiter(2, window=60, clock=clock)
    assert [limiter.check("a"), limiter.check("a")] == [0, 0]
    clock.now += 10
    assert limiter.check("a") == 50  # until the first request leaves the window
    assert limiter.check("b") == 0  # clients are counted apart
    clock.now += 50
    assert limiter.check("a") == 0


def test_a_refused_request_does_not_count():
    clock = Clock()
    limiter = RateLimiter(1, window=60, clock=clock)
    limiter.check("a")
    for _ in range(5):
        clock.now += 10
        limiter.check("a")
    clock.now += 10.5  # 60.5 s after the one request that counted
    assert limiter.check("a") == 0


def test_zero_turns_it_off():
    limiter = RateLimiter(0)
    assert all(limiter.check("a") == 0 for _ in range(100))


def test_idle_clients_are_forgotten(monkeypatch):
    monkeypatch.setattr(ratelimit, "MAX_CLIENTS", 3)
    clock = Clock()
    limiter = RateLimiter(1, window=60, clock=clock)
    for key in "abc":
        limiter.check(key)
    clock.now += 61
    limiter.check("d")
    limiter.check("e")  # past MAX_CLIENTS: a, b and c have been idle for a whole window
    assert set(limiter._hits) == {"d", "e"}


def test_the_daily_cap_counts_every_client_and_resets_at_utc_midnight():
    clock = Clock()
    clock.now = 86_400 * 20_000 + 3600  # 01:00 UTC
    cap = ratelimit.DailyCap(2, clock=clock)
    assert [cap.take(), cap.take()] == [0, 0] and cap.left == 0
    assert cap.take() == 23 * 3600  # until 00:00 UTC
    cap.give_back()  # one that never reached the LLM
    assert cap.take() == 0 and cap.take() > 0
    clock.now += 23 * 3600
    assert cap.take() == 0 and cap.left == 1


def test_a_daily_cap_of_zero_is_no_cap():
    cap = ratelimit.DailyCap(0)
    assert all(cap.take() == 0 for _ in range(500)) and cap.left is None
