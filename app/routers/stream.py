import asyncio
import json
import logging
from typing import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/stream",
    tags=["SSE 流式响应"],
)


def format_sse(
    data: dict,
    event: str = "message",
    event_id: int | None = None,
) -> str:
    """格式化 SSE 事件。"""

    lines = []

    if event_id is not None:
        lines.append(f"id: {event_id}")

    lines.append(f"event: {event}")

    lines.append(
        f"data: {json.dumps(data, ensure_ascii=False)}"
    )

    return "\n".join(lines) + "\n\n"


async def generate_events(
    request: Request,
) -> AsyncIterator[str]:
    """生成 SSE 数据流。"""

    steps = [
        "已接收工单分析请求",
        "正在读取工单内容",
        "正在分析问题类型",
        "正在检索相关解决方案",
        "工单分析完成",
    ]

    try:

        for index, message in enumerate(steps, start=1):

            # 检查客户端是否断开连接
            if await request.is_disconnected():
                logger.info("SSE client disconnected")
                return

            data = {
                "step": index,
                "message": message,
                "done": False,
            }

            yield format_sse(
                data,
                event="progress",
                event_id=index,
            )

            # 模拟耗时操作
            await asyncio.sleep(0.5)

        # 发送结束事件
        if not await request.is_disconnected():

            yield format_sse(
                {
                    "message": "全部处理完成",
                    "done": True,
                },
                event="done",
                event_id=len(steps) + 1,
            )

    except asyncio.CancelledError:

        logger.info("SSE streaming cancelled")

        raise


@router.get("/demo")
async def stream_demo(
    request: Request,
):
    """SSE 流式响应演示接口。"""

    return StreamingResponse(
        generate_events(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )