import hashlib
import json
import logging
import os
import uuid

from pathlib import Path

import redis

from dotenv import load_dotenv
from fastapi import HTTPException
from redis.exceptions import RedisError


logger = logging.getLogger(__name__)


# 加载项目根目录 .env
BASE_DIR = Path(__file__).resolve().parents[2]

load_dotenv(BASE_DIR / ".env")


# Redis 配置
IDEMPOTENCY_REDIS_URL = os.getenv(
    "IDEMPOTENCY_REDIS_URL",
    "redis://127.0.0.1:6379/4",
)

PROCESSING_TTL = int(
    os.getenv("IDEMPOTENCY_PROCESSING_TTL", "300")
)

COMPLETED_TTL = int(
    os.getenv("IDEMPOTENCY_COMPLETED_TTL", "86400")
)


# 创建 Redis 客户端
redis_client = redis.Redis.from_url(
    IDEMPOTENCY_REDIS_URL,
    decode_responses=True,
    socket_connect_timeout=1,
    socket_timeout=1,
)


# Lua：只有当前请求的 owner 匹配，才允许写入完成结果
COMPLETE_SCRIPT = """
local raw = redis.call('GET', KEYS[1])

if not raw then
    return 0
end

local current = cjson.decode(raw)

if current.owner ~= ARGV[1] then
    return 0
end

if current.fingerprint ~= ARGV[2] then
    return 0
end

redis.call(
    'SET',
    KEYS[1],
    ARGV[3],
    'EX',
    ARGV[4]
)

return 1
"""


# Lua：只有当前请求的 owner 匹配，才允许删除处理中状态
RELEASE_SCRIPT = """
local raw = redis.call('GET', KEYS[1])

if not raw then
    return 0
end

local current = cjson.decode(raw)

if current.owner == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end

return 0
"""


def build_idempotency_key(
    user_id: int,
    operation: str,
    client_key: str,
) -> str:

    """
    生成 Redis Key。

    使用 user_id 隔离不同用户。
    对客户端 Key 做 SHA256，避免直接暴露原始 Key。
    """

    key_hash = hashlib.sha256(
        client_key.encode("utf-8")
    ).hexdigest()

    return (
        f"enterprise-support-agent:"
        f"idempotency:v1:"
        f"{operation}:"
        f"user:{user_id}:"
        f"{key_hash}"
    )


def calculate_fingerprint(
    payload: dict,
) -> str:

    """
    对请求内容进行哈希。

    用于判断相同 Idempotency-Key
    是否对应相同请求内容。
    """

    canonical_data = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(
        canonical_data.encode("utf-8")
    ).hexdigest()


def _handle_existing_request(
    raw_data: str,
    fingerprint: str,
):

    """
    处理已经存在的幂等记录。
    """

    try:
        record = json.loads(raw_data)

    except json.JSONDecodeError as exc:

        logger.exception(
            "Invalid idempotency record"
        )

        raise HTTPException(
            status_code=503,
            detail="Idempotency record unavailable",
        ) from exc

    if not isinstance(record, dict):
        raise HTTPException(status_code=503, detail="Idempotency record unavailable")

    # 检查请求内容是否一致
    if record.get("fingerprint") != fingerprint:

        raise HTTPException(
            status_code=409,
            detail=(
                "Idempotency-Key has already been "
                "used with a different request payload"
            ),
        )

    # 请求已经完成
    if record.get("status") == "completed":

        return {
            "replay": True,
            "status_code": record["status_code"],
            "response_body": record["response_body"],
        }

    # 请求正在执行
    if record.get("status") == "processing":

        raise HTTPException(
            status_code=409,
            detail="Request is still being processed",
            headers={
                "Retry-After": "2",
            },
        )

    raise HTTPException(
        status_code=409,
        detail="Invalid idempotency state",
    )


def begin_idempotency(
    user_id: int,
    operation: str,
    client_key: str,
    payload: dict,
) -> dict:

    """
    开始一次幂等业务操作。

    如果是新请求：
        占用 Key，允许执行。

    如果是重复请求：
        返回之前的结果，或者拒绝并发执行。
    """

    if not 8 <= len(client_key) <= 128:

        raise HTTPException(
            status_code=400,
            detail="Invalid Idempotency-Key",
        )

    redis_key = build_idempotency_key(
        user_id,
        operation,
        client_key,
    )

    fingerprint = calculate_fingerprint(
        payload
    )

    try:

        # ① 先查询是否存在记录
        existing = redis_client.get(redis_key)

        if existing is not None:

            return _handle_existing_request(
                existing,
                fingerprint,
            )

        # ② 创建当前请求唯一的 owner
        owner = uuid.uuid4().hex

        processing_record = {
            "status": "processing",
            "fingerprint": fingerprint,
            "owner": owner,
        }

        # ③ SET NX EX 原子地占用 Key
        acquired = redis_client.set(
            redis_key,
            json.dumps(processing_record),
            nx=True,
            ex=PROCESSING_TTL,
        )

        if acquired:

            return {
                "replay": False,
                "redis_key": redis_key,
                "fingerprint": fingerprint,
                "owner": owner,
            }

        # ④ 如果占用失败，说明可能有并发请求
        existing = redis_client.get(redis_key)

        if existing is not None:

            return _handle_existing_request(
                existing,
                fingerprint,
            )

        raise HTTPException(
            status_code=409,
            detail="Unable to acquire idempotency key",
        )

    except RedisError as exc:

        logger.exception(
            "Idempotency Redis unavailable"
        )

        # 幂等性不能随意降级放行，否则可能重复创建数据
        raise HTTPException(
            status_code=503,
            detail="Idempotency service unavailable",
        ) from exc


def complete_idempotency(
    redis_key: str,
    owner: str,
    fingerprint: str,
    status_code: int,
    response_body: dict,
):

    """
    将请求标记为完成，并保存响应结果。
    """

    completed_record = {
        "status": "completed",
        "fingerprint": fingerprint,
        "status_code": status_code,
        "response_body": response_body,
    }

    serialized_data = json.dumps(
        completed_record,
        ensure_ascii=False,
    )

    try:

        result = redis_client.eval(
            COMPLETE_SCRIPT,
            1,
            redis_key,
            owner,
            fingerprint,
            serialized_data,
            COMPLETED_TTL,
        )

        if result != 1:

            raise HTTPException(
                status_code=503,
                detail="Failed to save idempotency result",
            )

    except RedisError as exc:

        logger.exception(
            "Failed to complete idempotency record"
        )

        raise HTTPException(
            status_code=503,
            detail="Idempotency service unavailable",
        ) from exc


def release_idempotency(
    redis_key: str,
    owner: str,
):

    """
    释放当前请求占用的 Key。

    只允许删除属于当前请求的处理中记录。
    """

    try:

        redis_client.eval(
            RELEASE_SCRIPT,
            1,
            redis_key,
            owner,
        )

    except RedisError:

        logger.exception(
            "Failed to release idempotency key"
        )