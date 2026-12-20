import logging
from datetime import datetime, timedelta, timezone

from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    Response,
)

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Ticket, User, TicketCreationRecord


from app.security import get_current_user

from app.schemas import (
    TicketCreate,
    TicketListResponse,
    TicketOut,
    TicketUpdate,
)

from app.services.rate_limiter import rate_limit

from app.services.ticket_cache import (
    get_cache_version,
    get_cached_value,
    set_cached_value,
    invalidate_cache_version,
    invalidate_ticket_cache,
    ticket_cache_version_key,
    ticket_cache_key,
)

from app.services.idempotency import (
    begin_idempotency,
    build_idempotency_key,
    calculate_fingerprint,
    COMPLETED_TTL,
    complete_idempotency,
    release_idempotency,
)


router = APIRouter(
    prefix="/tickets",
    tags=["工单管理"],
)

logger = logging.getLogger(__name__)



# =====================================================
# RBAC 权限辅助函数
# =====================================================

def _ensure_supported_role(
    current_user: User,
) -> None:
    """
    确认当前用户具有合法角色。
    """

    allowed_roles = {
        "user",
        "agent",
        "admin",
    }

    if current_user.role not in allowed_roles:

        raise HTTPException(
            status_code=403,
            detail="Invalid user role",
        )


def _get_accessible_ticket(
    db: Session,
    ticket_id: int,
    current_user: User,
) -> Ticket:
    """
    根据用户角色获取允许访问的工单。

    user：
        只能查询自己的工单。

    agent：
        可以查询所有工单。

    admin：
        可以查询所有工单。
    """

    _ensure_supported_role(current_user)

    statement = select(Ticket).where(
        Ticket.id == ticket_id
    )

    # 普通用户必须增加所属用户过滤条件
    if current_user.role == "user":

        statement = statement.where(
            Ticket.user_id == current_user.id
        )

    ticket = db.scalar(statement)

    if ticket is None:

        raise HTTPException(
            status_code=404,
            detail="Ticket not found",
        )

    return ticket


# =====================================================
# 工单列表缓存辅助函数
# =====================================================

def _ticket_list_version_key(scope: str) -> str:
    return f"tickets:v3:list:{scope}:version"


def _invalidate_ticket_list_cache(user_id: int | None) -> None:
    if user_id is not None:
        invalidate_cache_version(_ticket_list_version_key(f"user:{user_id}"))
    invalidate_cache_version(_ticket_list_version_key("staff"))


def _invalidate_ticket_related_cache(owner_id: int | None, ticket_id: int) -> None:
    invalidate_ticket_cache(owner_id, ticket_id)
    _invalidate_ticket_list_cache(owner_id)


# =====================================================
# 创建工单
# =====================================================

@router.post(
    "/",
    response_model=TicketOut,
    status_code=201,
)
def create_ticket(
    ticket_data: TicketCreate,
    response: Response,

    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
    ),

    db: Session = Depends(get_db),

    current_user: User = Depends(get_current_user),
):

    _ensure_supported_role(current_user)
    if not 8 <= len(idempotency_key) <= 128:
        raise HTTPException(status_code=400, detail="Invalid Idempotency-Key")

    payload = ticket_data.model_dump(mode="json")
    user_id = current_user.id
    redis_key = build_idempotency_key(user_id, "ticket-create", idempotency_key)
    fingerprint = calculate_fingerprint(payload)

    # Serialize creation per user, including requests whose Redis lease expired.
    db.scalar(select(User).where(User.id == user_id).with_for_update())
    record = db.scalar(select(TicketCreationRecord).where(
        TicketCreationRecord.key == redis_key
    ).with_for_update())
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if record is not None and record.expires_at > now:
        if record.fingerprint != fingerprint:
            raise HTTPException(status_code=409, detail="Idempotency-Key has already been used with a different request payload")
        response.headers["Idempotency-Replayed"] = "true"
        return record.response_body

    idempotency = begin_idempotency(
        user_id=user_id, operation="ticket-create", client_key=idempotency_key, payload=payload,
    )
    if idempotency["replay"]:
        response.status_code = idempotency["status_code"]
        response.headers["Idempotency-Replayed"] = "true"
        return idempotency["response_body"]

    response.headers["Idempotency-Replayed"] = "false"
    try:
        ticket = Ticket(**payload, status="open", user_id=user_id)
        db.add(ticket)
        db.flush()
        ticket_response = TicketOut.model_validate(ticket).model_dump(mode="json")
        expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=COMPLETED_TTL)
        if record is None:
            record = TicketCreationRecord(key=redis_key, fingerprint=fingerprint,
                                         response_body=ticket_response, expires_at=expires_at)
            db.add(record)
        else:
            record.fingerprint = fingerprint
            record.response_body = ticket_response
            record.expires_at = expires_at
        db.commit()
    except Exception:
        db.rollback()
        release_idempotency(redis_key=redis_key, owner=idempotency["owner"])
        raise

    _invalidate_ticket_list_cache(user_id)
    try:
        complete_idempotency(redis_key=redis_key, owner=idempotency["owner"],
                             fingerprint=fingerprint, status_code=201, response_body=ticket_response)
    except HTTPException:
        # The database already contains both the ticket and its replay result.
        logger.warning("Could not cache committed idempotency result", exc_info=True)
    return ticket_response


# =====================================================
# 工单列表
# =====================================================

@router.get(
    "",
    response_model=TicketListResponse,
)
def list_tickets(

    status: Literal["open", "closed"] | None = Query(
        default=None
    ),

    page: int = Query(
        default=1,
        ge=1,
    ),

    page_size: int = Query(
        default=10,
        ge=1,
        le=100,
    ),

    sort_order: Literal["asc", "desc"] = Query(
        default="desc"
    ),

    db: Session = Depends(get_db),

    current_user: User = Depends(get_current_user),

):

    _ensure_supported_role(current_user)

    original_role = current_user.role
    scope = f"user:{current_user.id}" if original_role == "user" else "staff"
    version = get_cache_version(_ticket_list_version_key(scope))
    cache_key = None
    if version is not None:
        cache_key = f"tickets:v3:list:{scope}:{version}:{status or 'all'}:{page}:{page_size}:{sort_order}"
        cached = get_cached_value(cache_key)
        if cached is not None:
            try:
                return TicketListResponse.model_validate(cached)
            except ValidationError:
                logger.warning("Invalid cached ticket list: %s", cache_key)

    # End the authentication read transaction before taking a new snapshot.
    db.rollback()
    _ensure_supported_role(current_user)
    if current_user.role != original_role:
        cache_key = None

    # ① 构造查询条件
    filters = []

    # ② 普通用户只能查看自己的工单
    if current_user.role == "user":

        filters.append(
            Ticket.user_id == current_user.id
        )

    # agent 和 admin 不增加用户归属限制
    # 因此可以查询全部工单

    if status is not None:

        filters.append(
            Ticket.status == status
        )

    # ③ 查询总数
    total = db.scalar(
        select(func.count())
        .select_from(Ticket)
        .where(*filters)
    ) or 0

    # ④ 查询工单
    statement = select(Ticket).where(*filters)

    # ⑤ 排序
    if sort_order == "asc":

        statement = statement.order_by(
            Ticket.id.asc()
        )

    else:

        statement = statement.order_by(
            Ticket.id.desc()
        )

    # ⑥ 分页
    offset = (page - 1) * page_size

    tickets = db.scalars(
        statement
        .offset(offset)
        .limit(page_size)
    ).all()

    result = TicketListResponse(
        items=[TicketOut.model_validate(ticket) for ticket in tickets],
        total=total, page=page, page_size=page_size,
    )
    if cache_key is not None:
        set_cached_value(cache_key, result.model_dump(mode="json"))
    return result


# =====================================================
# 查询工单详情
# =====================================================

@router.get(
    "/{ticket_id}",
    response_model=TicketOut,
    dependencies=[
        Depends(
            rate_limit(
                limit=30,
                window_seconds=60,
                scope="ticket-read",
            )
        )
    ],
)
def get_ticket(

    ticket_id: int,

    response: Response,

    db: Session = Depends(get_db),

    current_user: User = Depends(get_current_user),

):

    _ensure_supported_role(current_user)

    original_role = current_user.role
    version = get_cache_version(ticket_cache_version_key(ticket_id))
    cache_key = None
    if version is not None:
        cache_key = ticket_cache_key(current_user.id, ticket_id, current_user.role, version)
        cached = get_cached_value(cache_key)
        if cached is not None:
            try:
                result = TicketOut.model_validate(cached)
                response.headers["X-Cache"] = "HIT"
                return result
            except ValidationError:
                logger.warning("Invalid cached ticket: %s", cache_key)

    db.rollback()
    _ensure_supported_role(current_user)
    if current_user.role != original_role:
        cache_key = None
    ticket = _get_accessible_ticket(db, ticket_id, current_user)
    ticket_data = TicketOut.model_validate(ticket).model_dump(mode="json")
    if cache_key is not None:
        set_cached_value(cache_key, ticket_data)
    response.headers["X-Cache"] = "MISS"
    return ticket_data


# =====================================================
# 修改工单
# =====================================================

@router.patch(
    "/{ticket_id}",
    response_model=TicketOut,
)
def update_ticket(

    ticket_id: int,

    ticket_data: TicketUpdate,

    db: Session = Depends(get_db),

    current_user: User = Depends(get_current_user),

):

    # ① 根据角色获取工单
    ticket = _get_accessible_ticket(
        db,
        ticket_id,
        current_user,
    )

    # ② 保存原始所有者 ID
    owner_id = ticket.user_id

    # ③ 获取需要修改的字段
    update_data = ticket_data.model_dump(
        exclude_unset=True
    )

    for field, value in update_data.items():

        setattr(
            ticket,
            field,
            value,
        )

    # ④ 提交数据库
    db.commit()

    db.refresh(ticket)

    # ⑤ 使缓存失效
    _invalidate_ticket_related_cache(
        owner_id=owner_id,
        ticket_id=ticket.id,
    )

    return ticket


# =====================================================
# 关闭工单
# =====================================================

@router.patch(
    "/{ticket_id}/close",
    response_model=TicketOut,
)
def close_ticket(

    ticket_id: int,

    db: Session = Depends(get_db),

    current_user: User = Depends(get_current_user),

):

    # ① 根据角色获取工单
    ticket = _get_accessible_ticket(
        db,
        ticket_id,
        current_user,
    )

    if ticket.status == "closed":

        raise HTTPException(
            status_code=400,
            detail="Ticket is already closed",
        )

    owner_id = ticket.user_id

    # ② 修改状态
    ticket.status = "closed"

    db.commit()

    db.refresh(ticket)

    # ③ 清除相关缓存
    _invalidate_ticket_related_cache(
        owner_id=owner_id,
        ticket_id=ticket.id,
    )

    return ticket


# =====================================================
# 删除工单
# =====================================================

@router.delete(
    "/{ticket_id}",
)
def delete_ticket(

    ticket_id: int,

    db: Session = Depends(get_db),

    current_user: User = Depends(get_current_user),

):

    # ① 根据角色获取工单
    ticket = _get_accessible_ticket(
        db,
        ticket_id,
        current_user,
    )

    owner_id = ticket.user_id

    # ② 删除工单
    db.delete(ticket)

    db.commit()

    # ③ 清除缓存
    _invalidate_ticket_related_cache(
        owner_id=owner_id,
        ticket_id=ticket_id,
    )

    return {
        "message": "Ticket deleted successfully",
        "ticket_id": ticket_id,
    }