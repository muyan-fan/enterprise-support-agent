
import codecs
import os
from pathlib import Path
from uuid import uuid4

import aiofiles
from fastapi import UploadFile


# 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 文件保存目录
UPLOAD_ROOT = PROJECT_ROOT / "uploads"

# 最大文件大小：10 MB
MAX_UPLOAD_SIZE = 10 * 1024 * 1024

# 每次读取 1 MB
CHUNK_SIZE = 1024 * 1024


class FileTooLargeError(Exception):
    """上传文件超过大小限制。"""
    pass


class InvalidFileContentError(Exception):
    pass


class EmptyUploadError(Exception):
    """上传了空文件。"""
    pass


def get_safe_filename(filename: str | None) -> str:
    """
    清理客户端传来的文件名，只保留最后一级文件名。
    同时处理 Windows 和 Linux 路径分隔符。
    """
    return (filename or "").replace("\\", "/").rsplit("/", 1)[-1]


async def save_upload_file(
    upload_file: UploadFile,
    user_id: int,
) -> dict:
    """
    将上传文件保存到用户独立目录。
    使用 UUID 生成存储文件名，避免文件覆盖。
    """

    original_filename = get_safe_filename(
        upload_file.filename
    )

    suffix = Path(original_filename).suffix.lower()

    # 按用户 ID 创建独立目录
    user_dir = UPLOAD_ROOT / str(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)

    # 生成唯一文件 ID
    file_id = uuid4().hex

    # 实际保存文件名不使用用户提供的文件名
    storage_filename = f"{file_id}{suffix}"

    final_path = user_dir / storage_filename

    # 临时文件，写入完成后再正式命名
    temp_path = user_dir / f".{file_id}.part"

    file_size = 0
    text_decoder = codecs.getincrementaldecoder("utf-8-sig")() if suffix == ".txt" else None
    signatures = {".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}


    try:
        # 分块异步读取和写入
        async with aiofiles.open(temp_path, "wb") as output:
            while True:
                chunk = await upload_file.read(CHUNK_SIZE)

                if not chunk:
                    break

                if file_size == 0 and suffix in signatures and not chunk.startswith(signatures[suffix]):
                    raise InvalidFileContentError
                if text_decoder is not None:
                    try:
                        if "\x00" in text_decoder.decode(chunk):
                            raise InvalidFileContentError
                    except UnicodeDecodeError as exc:
                        raise InvalidFileContentError from exc
                file_size += len(chunk)

                # 检查实际读取的文件大小
                if file_size > MAX_UPLOAD_SIZE:
                    raise FileTooLargeError

                await output.write(chunk)

        if file_size == 0:
            raise EmptyUploadError

        if text_decoder is not None:
            try:
                text_decoder.decode(b"", final=True)
            except UnicodeDecodeError as exc:
                raise InvalidFileContentError from exc

        # 写入成功后再正式保存
        os.replace(temp_path, final_path)

        return {
            "file_id": file_id,
            "filename": original_filename,
            "content_type": upload_file.content_type,
            "size_bytes": file_size,
        }

    finally:
        temp_path.unlink(missing_ok=True)
        await upload_file.close()
