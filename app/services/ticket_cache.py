import json
import logging
import os
from pathlib import Path
from uuid import uuid4

import redis
from dotenv import load_dotenv
from redis.exceptions import RedisError


logger = logging.getLogger(__name__)


# 加载项目根目录的 .env
BASE_DIR = Path(__file__).resolve().parents[2]

load_dotenv(BASE_DIR / ".env")


# Redis 配置
REDIS_CACHE_URL = os.getenv(
    "REDIS_CACHE_URL",
    "redis://127.0.0.1:6379/0",
)

TICKET_CACHE_TTL = int(
    os.getenv("TICKET_CACHE_TTL_SECONDS", "60")
)

if TICKET_CACHE_TTL <= 0:
    raise ValueError("TICKET_CACHE_TTL_SECONDS must be positive")


# 创建 Redis 客户端
redis_client = redis.Redis.from_url(
    REDIS_CACHE_URL,
    decode_responses=True,
    socket_connect_timeout=1,
    socket_timeout=1,
)


def get_cache_version(key: str) -> str | None:
    """Capture the generation before querying the database."""
    try:
        version = redis_client.get(key)
        if version is None:
            redis_client.set(key, uuid4().hex, nx=True, ex=2 * TICKET_CACHE_TTL)
            version = redis_client.get(key)
        return version
    except RedisError:
        logger.warning("Cache version unavailable", exc_info=True)
        return None


def invalidate_cache_version(key: str) -> None:
    try:
        redis_client.set(key, uuid4().hex, ex=2 * TICKET_CACHE_TTL)
    except RedisError:
        logger.warning("Cache invalidation failed: %s", key, exc_info=True)


def get_cached_value(key: str) -> dict | None:
    try:
        raw = redis_client.get(key)
        if raw is not None:
            result = json.loads(raw)
            if isinstance(result, dict):
                return result
    except (RedisError, ValueError, TypeError):
        logger.warning("Cache read failed: %s", key, exc_info=True)
    return None


def set_cached_value(key: str, data: dict) -> None:
    try:
        redis_client.setex(key, TICKET_CACHE_TTL, json.dumps(data, ensure_ascii=False))
    except RedisError:
        logger.warning("Cache write failed: %s", key, exc_info=True)


def ticket_cache_version_key(ticket_id: int) -> str:
    return f"enterprise-support-agent:cache:ticket:v3:version:{ticket_id}"


def ticket_cache_key(user_id: int, ticket_id: int, role: str, version: str) -> str:
    return f"enterprise-support-agent:cache:ticket:v3:{role}:{user_id}:{ticket_id}:{version}"


def invalidate_ticket_cache(user_id: int | None, ticket_id: int) -> None:
    invalidate_cache_version(ticket_cache_version_key(ticket_id))
