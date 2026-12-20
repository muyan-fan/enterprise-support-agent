"""Keep the entire suite independent of developer infrastructure."""
import os

# Set before application modules are imported at collection time. Any missing
# dependency override fails against an unused local port, not a real service.
os.environ.update({
    "DATABASE_URL": "mysql+pymysql://test:test@127.0.0.1:1/test",
    "SECRET_KEY": "test-only-jwt-key",
    "ALGORITHM": "HS256",
    "ACCESS_TOKEN_EXPIRE_MINUTES": "30",
    "REDIS_URL": "redis://127.0.0.1:1/0",
    "REDIS_CACHE_URL": "redis://127.0.0.1:1/0",
    "CELERY_BROKER_URL": "redis://127.0.0.1:1/1",
    "CELERY_RESULT_BACKEND": "redis://127.0.0.1:1/2",
    "RATE_LIMIT_REDIS_URL": "redis://127.0.0.1:1/3",
    "IDEMPOTENCY_REDIS_URL": "redis://127.0.0.1:1/4",
})
