
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.routers.tickets import _get_accessible_ticket
from app.security import get_current_user
from app.tasks.ticket_tasks import analyze_ticket


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/background-tasks",
    tags=["后台任务"],
)


@router.post(
    "/tickets/{ticket_id}/analyze",
    status_code=status.HTTP_202_ACCEPTED,
)
def enqueue_ticket_analysis(
    ticket_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    提交工单分析任务到 Celery 队列。
    """

    ticket = _get_accessible_ticket(db, ticket_id, current_user)

    try:
        # 将任务发送到 Redis 消息队列
        task = analyze_ticket.delay(
            ticket.id,
            ticket.title,
            ticket.description,
        )

    except Exception as exc:
        logger.exception(
            "Failed to enqueue ticket analysis: ticket_id=%s",
            ticket_id,
        )

        raise HTTPException(
            status_code=503,
            detail="Task queue is currently unavailable",
        ) from exc

    return {
        "task_id": task.id,
        "status": "queued",
        "message": "Ticket analysis task submitted successfully",
    }
