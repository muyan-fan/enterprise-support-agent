
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)

from app.models import User
from app.schemas import FileUploadOut
from app.security import get_current_user
from app.services.file_service import (
    EmptyUploadError,
    FileTooLargeError,
    InvalidFileContentError,
    get_safe_filename,
    save_upload_file,
)


router = APIRouter(
    prefix="/files",
    tags=["文件管理"],
)


# 允许上传的文件类型
ALLOWED_FILE_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".txt": "text/plain",
}


@router.post(
    "/upload",
    response_model=FileUploadOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_file(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    """
    上传文件，需要登录。
    """

    # 清理原始文件名
    filename = get_safe_filename(file.filename)

    if not filename:
        raise HTTPException(
            status_code=400,
            detail="Filename is required",
        )

    # 获取文件扩展名
    suffix = Path(filename).suffix.lower()

    # 检查扩展名
    if suffix not in ALLOWED_FILE_TYPES:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file type",
        )

    # 检查客户端提供的 MIME 类型
    expected_content_type = ALLOWED_FILE_TYPES[suffix]

    if file.content_type != expected_content_type:
        raise HTTPException(
            status_code=415,
            detail="File content type does not match extension",
        )

    try:
        # 调用 Service 层保存文件
        result = await save_upload_file(
            upload_file=file,
            user_id=current_user.id,
        )

        return result

    except FileTooLargeError as exc:
        raise HTTPException(
            status_code=413,
            detail="File size exceeds 10 MB",
        ) from exc

    except EmptyUploadError as exc:
        raise HTTPException(
            status_code=400,
            detail="Empty files are not allowed",
        ) from exc

    except InvalidFileContentError as exc:
        raise HTTPException(status_code=415, detail="File content does not match extension") from exc
