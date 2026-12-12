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
