import httpx

from fastapi import Request


def create_http_client() -> httpx.AsyncClient:
    """
    创建统一 HTTP 客户端。

    整个 FastAPI 应用共享该客户端。
    """

    timeout = httpx.Timeout(
        connect=5.0,
        read=30.0,
        write=15.0,
        pool=5.0,
    )

    limits = httpx.Limits(
        max_connections=30,
        max_keepalive_connections=10,
        keepalive_expiry=30.0,
    )

    return httpx.AsyncClient(
        base_url="https://jsonplaceholder.typicode.com",
        timeout=timeout,
        limits=limits,
        follow_redirects=False,
    )


def get_http_client(
    request: Request,
) -> httpx.AsyncClient:
    """
    获取应用生命周期内的 HTTP 客户端。
    """

    return request.app.state.http_client