
import asyncio

import httpx
import pytest

from app.services.external_service import get_external_post


BASE_URL = "https://jsonplaceholder.typicode.com"

EXPECTED_POST = {
    "userId": 1,
    "id": 1,
    "title": "test title",
    "body": "test body",
}


def test_get_external_post_success():
    """测试正常获取文章。"""

    def handler(request):
        assert request.method == "GET"
        assert request.url.path == "/posts/1"

        return httpx.Response(
            200,
            json=EXPECTED_POST,
        )

    async def run_test():
        transport = httpx.MockTransport(handler)

        async with httpx.AsyncClient(
            base_url=BASE_URL,
            transport=transport,
        ) as client:
            return await get_external_post(
                client,
                post_id=1,
            )

    result = asyncio.run(run_test())

    assert result == EXPECTED_POST


def test_get_external_post_retries_on_503():
    """测试 503 错误后自动重试。"""

    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1

        if calls == 1:
            return httpx.Response(
                503,
                json={"detail": "Service unavailable"},
            )

        return httpx.Response(
            200,
            json=EXPECTED_POST,
        )

    async def run_test():
        transport = httpx.MockTransport(handler)

        async with httpx.AsyncClient(
            base_url=BASE_URL,
            transport=transport,
        ) as client:
            return await get_external_post(
                client,
                post_id=1,
            )

    result = asyncio.run(run_test())

    assert result == EXPECTED_POST
    assert calls == 2


def test_get_external_post_does_not_retry_on_404():
    """测试 404 不进行重试。"""

    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1

        return httpx.Response(
            404,
            json={"detail": "Not found"},
        )

    async def run_test():
        transport = httpx.MockTransport(handler)

        async with httpx.AsyncClient(
            base_url=BASE_URL,
            transport=transport,
        ) as client:
            await get_external_post(
                client,
                post_id=999,
            )

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(run_test())

    assert calls == 1


def test_get_external_post_retries_on_connection_error():
    """测试连接错误达到最大次数后抛出异常。"""

    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1

        raise httpx.ConnectError(
            "Connection failed",
            request=request,
        )

    async def run_test():
        transport = httpx.MockTransport(handler)

        async with httpx.AsyncClient(
            base_url=BASE_URL,
            transport=transport,
        ) as client:
            await get_external_post(
                client,
                post_id=1,
            )

    with pytest.raises(httpx.RequestError):
        asyncio.run(run_test())

    assert calls == 3
