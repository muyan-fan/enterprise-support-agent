
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
UserRole = Literal["user", "agent", "admin"]

class TicketCreate(BaseModel):
    """创建工单时接收的请求数据。"""

    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=2000)
    priority: Literal["low", "medium", "high"] = "medium"


class TicketUpdate(BaseModel):
    """更新工单时接收的请求数据，允许只修改部分字段。"""

    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )
    description: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000,
    )
    priority: Literal["low", "medium", "high"] | None = None

    @field_validator("title", "description", "priority")
    @classmethod
    def reject_explicit_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class TicketOut(BaseModel):
    """返回给客户端的工单数据。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    priority: str
    status: str

class UserRegister(BaseModel):
    """用户注册请求体。"""

    username: str = Field(
        min_length=3,
        max_length=50,
    )
    password: str = Field(
        min_length=8,
        max_length=128,
    )


class UserOut(BaseModel):
    """返回给客户端的用户信息，不包含密码或密码哈希。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: UserRole
class UserRoleUpdate(BaseModel):
    """管理员修改用户角色时使用。"""

    role: UserRole

class UserLogin(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"

class TicketListResponse(BaseModel):
    """分页查询工单的响应。"""

    items: list[TicketOut]
    total: int
    page: int
    page_size: int


class FileUploadOut(BaseModel):
    """文件上传成功后返回的信息。"""

    file_id: str
    filename: str
    content_type: str
    size_bytes: int
