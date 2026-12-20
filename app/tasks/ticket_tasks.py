
import logging
import time

from app.celery_app import celery


logger = logging.getLogger(__name__)


@celery.task(
    name="app.tasks.ticket_tasks.analyze_ticket"
)
def analyze_ticket(
    ticket_id: int,
    title: str,
    description: str,
) -> dict:
    """
    后台分析工单，给出优先级建议。

    目前使用简单关键词规则模拟业务处理。
    后续可以替换为 LLM 分析。
    """

    logger.info(
        "Starting ticket analysis: ticket_id=%s",
        ticket_id,
    )

    # 仅用于演示后台耗时任务
    # 实际项目中替换成真正的业务处理逻辑
    time.sleep(2)

    content = f"{title} {description}".lower()

    urgent_keywords = [
        "无法登录",
        "支付失败",
        "系统宕机",
        "系统崩溃",
        "无法使用",
        "urgent",
        "crash",
        "down",
    ]

    matched_keyword = next(
        (
            keyword
            for keyword in urgent_keywords
            if keyword in content
        ),
        None,
    )

    if matched_keyword:
        suggested_priority = "high"
        reason = f"检测到紧急关键词：{matched_keyword}"
    else:
        suggested_priority = "medium"
        reason = "未检测到明显的紧急关键词"

    result = {
        "ticket_id": ticket_id,
        "suggested_priority": suggested_priority,
        "reason": reason,
        "processed": True,
    }

    logger.info(
        "Ticket analysis completed: ticket_id=%s",
        ticket_id,
    )

    return result
