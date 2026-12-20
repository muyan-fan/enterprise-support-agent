import logging
import os
from dataclasses import dataclass
from pathlib import Path

import redis
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Response
from redis.exceptions import RedisError

from app.models import User
from app.security import get_current_user


logger = logging.getLogger(__name__)


# 加载项目根目录 .env
BASE_DIR = Path(__file__).resolve().parents[2]

load_dotenv(BASE_DIR / ".env")


# Redis 限流数据库配置
RATE_LIMIT_REDIS_URL = os.getenv(
    "RATE_LIMIT_REDIS_URL",
    "redis://127.0.0.1:6379/3",
)


# 创建 Redis 客户端
redis_client = redis.Redis.from_url(
    RATE_LIMIT_REDIS_URL,
    decode_responses=True,
    socket_connect_timeout=1,
    socket_timeout=1,
)


# Lua 脚本：原子地增加计数并设置过期时间
RATE_LIMIT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])

local ttl = redis.call('TTL', KEYS[1])

if current == 1 or ttl < 0 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
    ttl = tonumber(ARGV[1])
end

return {current, ttl}
"""


@dataclass
class RateLimitDecision:
    allowed: bool
    limit: int
    remaining: int
    retry_after: int
    reset_after: int


def consume_rate_limit(
    user_id: int,
    scope: str,
    limit: int,
    window_seconds: int,
) -> RateLimitDecision:

    """
    消耗一次请求额度。

    使用 Redis + Lua 保证计数和设置 TTL 的原子性。
    """

    key = (
        f"enterprise-support-agent:"
        f"rate-limit:v1:"
        f"{scope}:"
        f"user:{user_id}"
    )

    result = redis_client.eval(
        RATE_LIMIT_SCRIPT,
        1,
        key,
        window_seconds,
    )

    current_count = int(result[0])
    ttl = int(result[1])

    remaining = max(
        limit - current_count,
        0,
    )

    allowed = current_count <= limit

    return RateLimitDecision(
        allowed=allowed,
        limit=limit,
        remaining=remaining,
        retry_after=max(ttl, 1) if not allowed else 0,
        reset_after=max(ttl, 0),
    )


def rate_limit(
    limit: int,
    window_seconds: int,
    scope: str,
):
    """
    创建 FastAPI 限流依赖。

    默认采用 fail-open：
    Redis 不可用时允许请求继续执行，
    同时记录日志。
    """

    if limit <= 0 or window_seconds <= 0:
        raise ValueError(
            "limit and window_seconds must be positive"
        )

    def dependency(
        response: Response,
        current_user: User = Depends(get_current_user),
    ):

        try:

            decision = consume_rate_limit(
                user_id=current_user.id,
                scope=scope,
                limit=limit,
                window_seconds=window_seconds,
            )

        except RedisError:

            logger.exception(
                "Rate limiter Redis unavailable"
            )

            # Redis 故障时采用 fail-open
            response.headers[
                "X-RateLimit-Status"
            ] = "unavailable"

            return

        # 添加限流响应头
        response.headers[
            "X-RateLimit-Limit"
        ] = str(decision.limit)

        response.headers[
            "X-RateLimit-Remaining"
        ] = str(decision.remaining)

        response.headers[
            "X-RateLimit-Reset-After"
        ] = str(decision.reset_after)

        if not decision.allowed:

            raise HTTPException(
                status_code=429,
                detail=(
                    "Too many requests. "
                    "Please try again later."
                ),
                headers={
                    "Retry-After": str(
                        decision.retry_after
                    ),
                    "X-RateLimit-Limit": str(
                        decision.limit
                    ),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset-After": str(decision.reset_after),
                },
            )

    return dependency