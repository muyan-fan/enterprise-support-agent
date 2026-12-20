import pytest

from fastapi import HTTPException, Response
from redis.exceptions import RedisError
from types import SimpleNamespace

from app.services import rate_limiter


class FakeRedis:

    def __init__(self):
        self.data = {}
        self.ttls = {}

    def eval(
        self,
        script,
        numkeys,
        key,
        window_seconds,
    ):

        current = self.data.get(key, 0) + 1

        self.data[key] = current

        if current == 1 or key not in self.ttls:
            self.ttls[key] = window_seconds

        return [
            current,
            self.ttls[key],
        ]


def test_rate_limit_allows_requests(monkeypatch):

    fake = FakeRedis()

    monkeypatch.setattr(
        rate_limiter,
        "redis_client",
        fake,
    )

    result = rate_limiter.consume_rate_limit(
        user_id=1,
        scope="ticket-read",
        limit=3,
        window_seconds=60,
    )

    assert result.allowed is True
    assert result.remaining == 2


def test_rate_limit_blocks_excess_requests(monkeypatch):

    fake = FakeRedis()

    monkeypatch.setattr(
        rate_limiter,
        "redis_client",
        fake,
    )

    for _ in range(3):
        rate_limiter.consume_rate_limit(
            user_id=1,
            scope="ticket-read",
            limit=3,
            window_seconds=60,
        )

    result = rate_limiter.consume_rate_limit(
        user_id=1,
        scope="ticket-read",
        limit=3,
        window_seconds=60,
    )

    assert result.allowed is False
    assert result.remaining == 0
    assert result.retry_after > 0


def test_rate_limit_user_isolation(monkeypatch):

    fake = FakeRedis()

    monkeypatch.setattr(
        rate_limiter,
        "redis_client",
        fake,
    )

    rate_limiter.consume_rate_limit(
        user_id=1,
        scope="ticket-read",
        limit=1,
        window_seconds=60,
    )

    result = rate_limiter.consume_rate_limit(
        user_id=2,
        scope="ticket-read",
        limit=1,
        window_seconds=60,
    )

    assert result.allowed is True


def test_rate_limit_returns_429(monkeypatch):

    fake = FakeRedis()

    monkeypatch.setattr(
        rate_limiter,
        "redis_client",
        fake,
    )

    dependency = rate_limiter.rate_limit(
        limit=1,
        window_seconds=60,
        scope="ticket-read",
    )

    user = SimpleNamespace(id=1)

    dependency(
        response=Response(),
        current_user=user,
    )

    with pytest.raises(HTTPException) as exc:

        dependency(
            response=Response(),
            current_user=user,
        )

    assert exc.value.status_code == 429


def test_rate_limit_fails_open_when_redis_unavailable(
    monkeypatch,
):

    class BrokenRedis:

        def eval(self, *args, **kwargs):
            raise RedisError("Redis unavailable")

    monkeypatch.setattr(
        rate_limiter,
        "redis_client",
        BrokenRedis(),
    )

    dependency = rate_limiter.rate_limit(
        limit=1,
        window_seconds=60,
        scope="ticket-read",
    )

    response = Response()

    dependency(
        response=response,
        current_user=SimpleNamespace(id=1),
    )

    assert (
        response.headers["X-RateLimit-Status"]
        == "unavailable"
    )