from fastapi.testclient import TestClient
from app.main import app
from app.database import engine
from app.tasks import ticket_tasks
from app.services import rate_limiter, idempotency


def test_httpx_lifespan_and_pool():
    with TestClient(app):
        client = app.state.http_client
        assert not client.is_closed
        assert client.timeout.connect == 5.0
        assert client.timeout.read == 30.0
        assert client.timeout.pool == 5.0
    assert client.is_closed


def test_pool_and_redis_databases():
    assert engine.pool.size() > 0
    assert engine.pool.timeout() > 0
    assert rate_limiter.redis_client.connection_pool.connection_kwargs["db"] == 3
    assert idempotency.redis_client.connection_pool.connection_kwargs["db"] == 4


def test_celery_task_returns_analysis(monkeypatch):
    monkeypatch.setattr(ticket_tasks.time, "sleep", lambda seconds: None)
    result = ticket_tasks.analyze_ticket.apply(args=(42, "urgent", "test")).get()
    assert result["ticket_id"] == 42
    assert result["suggested_priority"] == "high"
    assert result["processed"] is True
