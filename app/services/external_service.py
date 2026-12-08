
import asyncio
from typing import Any

import httpx


MAX_ATTEMPTS = 3
RETRY_BASE_DELAY = 0.2


async def get_external_post(
    client: httpx.AsyncClient,
    post_id: int,
) -> dict[str, Any]:
    """
    调用第三方 API 获取文章。
    对网络异常、超时和 5xx 错误进行有限重试。
    """

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = await client.get(
                f"/posts/{post_id}"
            )

            response.raise_for_status()

            data = response.json()

            if not isinstance(data, dict):
                raise ValueError(
                    "Invalid external API response"
                )

            return data

        except httpx.TimeoutException:
            if attempt == MAX_ATTEMPTS:
                raise

        except httpx.RequestError:
            if attempt == MAX_ATTEMPTS:
                raise

        except httpx.HTTPStatusError as exc:
            # 只有 5xx 服务端错误才进行重试
            if (
                exc.response.status_code < 500
                or attempt == MAX_ATTEMPTS
            ):
                raise

        # 逐渐增加等待时间，避免立即重复请求
        await asyncio.sleep(
            RETRY_BASE_DELAY * attempt
        )

    raise RuntimeError("External API request failed")
