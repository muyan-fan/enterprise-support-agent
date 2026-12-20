from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db

from app.models import User

from app.schemas import (
    Token,
    UserLogin,
    UserOut,
    UserRegister,
    UserRoleUpdate,
)

from app.security import (
    create_access_token,
    hash_password,
    verify_password,
    get_current_user,
    require_roles,
)


router = APIRouter(
    prefix="/users",
    tags=["users"],
)


# =====================================================
# 用户注册
# =====================================================

@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
)
def register_user(

    user_data: UserRegister,

    db: Session = Depends(get_db),

):

    # ① 检查用户名是否存在
    existing_user = db.scalar(
        select(User).where(
            User.username == user_data.username
        )
    )

    if existing_user is not None:

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists",
        )

    # ② 创建用户
    # 普通注册用户一律为 user
    user = User(
        username=user_data.username,
        hashed_password=hash_password(
            user_data.password
        ),
        role="user",
    )

    try:

        db.add(user)

        db.commit()

        db.refresh(user)

    except IntegrityError:

        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists",
        )

    return user


# =====================================================
# 用户登录
# =====================================================

@router.post(
    "/login",
    response_model=Token,
)
def login_user(

    user_data: UserLogin,

    db: Session = Depends(get_db),

):

    # ① 根据用户名查询用户
    user = db.scalar(
        select(User).where(
            User.username == user_data.username
        )
    )

    # ② 验证账号和密码
    if user is None or not verify_password(
        user_data.password,
        user.hashed_password,
    ):

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )

    # ③ 创建 JWT
    access_token = create_access_token(
        data={
            "sub": str(user.id)
        }
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
    }


# =====================================================
# 查询当前用户信息
# =====================================================

@router.get(
    "/me",
    response_model=UserOut,
)
def read_current_user(

    current_user: User = Depends(
        get_current_user
    ),

):

    return current_user


# =====================================================
# 管理员：查询用户列表
# =====================================================

@router.get(
    "/",
    response_model=list[UserOut],
)
def list_users(

    skip: int = Query(
        default=0,
        ge=0,
    ),

    limit: int = Query(
        default=20,
        ge=1,
        le=100,
    ),

    current_admin: User = Depends(
        require_roles("admin")
    ),

    db: Session = Depends(get_db),

):

    # ① 查询用户
    users = db.scalars(
        select(User)
        .order_by(User.id.asc())
        .offset(skip)
        .limit(limit)
    ).all()

    # ② 返回用户列表
    return users


# =====================================================
# 管理员：修改用户角色
# =====================================================

@router.patch(
    "/{user_id}/role",
    response_model=UserOut,
)
def update_user_role(

    user_id: int,

    role_data: UserRoleUpdate,

    current_admin: User = Depends(
        require_roles("admin")
    ),

    db: Session = Depends(get_db),

):

    # Lock administrators first in a consistent order and recheck the caller.
    # This prevents two administrators from concurrently removing each other.
    admin_id = current_admin.id
    admin_users = db.scalars(
        select(User).where(User.role == "admin").order_by(User.id)
        .with_for_update().execution_options(populate_existing=True)
    ).all()
    if not any(user.id == admin_id for user in admin_users):
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    # ① 查询目标用户
    target_user = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update().execution_options(populate_existing=True)
    )

    if target_user is None:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    # ② 不允许修改自己的角色
    if (
        target_user.id == admin_id
        and target_user.role != role_data.role
    ):

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot change your own role",
        )

    # ③ 防止系统失去最后一个管理员
    if (
        target_user.role == "admin"
        and role_data.role != "admin"
    ):

        if len(admin_users) <= 1:

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The system must have at least one admin",
            )

    # ④ 修改角色
    target_user.role = role_data.role

    try:

        db.commit()

        db.refresh(target_user)

    except Exception:

        db.rollback()

        raise

    return target_user