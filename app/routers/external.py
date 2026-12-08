
import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Request

from app.models import User
from app.security import get_current_user
from app.services.external_service import get_external_post


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/external",
    tags=["外部 API 调用"],
)


@router.get("/posts/{post_id}")
async def read_external_post(
    request: Request,
    post_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
):
    """
    获取第三方 API 中指定 ID 的文章。
    """

    # 从 FastAPI 应用状态中获取共享 HTTPX 客户端
    client: httpx.AsyncClient = request.app.state.http_client

    try:
        # 调用 Service 层
        return await get_external_post(
            client=client,
            post_id=post_id,
        )

    except httpx.TimeoutException as exc:
        # 外部 API 请求超时
        logger.warning(
            "External API timeout, post_id=%s",
            post_id,
        )

        raise HTTPException(
            status_code=504,
            detail="External API request timed out",
        ) from exc

    except httpx.HTTPStatusError as exc:
        # 外部 API 返回了错误 HTTP 状态码
        upstream_status = exc.response.status_code

        logger.warning(
            "External API returned status %s",
            upstream_status,
        )

        if upstream_status == 404:
            raise HTTPException(
                status_code=404,
                detail="External post not found",
            ) from exc

        raise HTTPException(
            status_code=502,
            detail="External API returned an error",
        ) from exc

    except httpx.RequestError as exc:
        # 网络连接失败、DNS 错误等
        logger.warning(
            "External API connection error: %s",
            exc,
        )

        raise HTTPException(
            status_code=502,
            detail="Could not connect to external API",
        ) from exc

    except ValueError as exc:
        # 第三方 API 返回了无法解析或不符合预期的数据
        logger.warning(
            "External API returned invalid data: %s",
            exc,
        )

        raise HTTPException(
            status_code=502,
            detail="External API returned invalid data",
        ) from exc
