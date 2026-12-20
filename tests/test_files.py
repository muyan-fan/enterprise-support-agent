
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.security import get_current_user
from app.services import file_service


@pytest.fixture
def client(tmp_path, monkeypatch):
    # 将上传目录临时改为 pytest 提供的目录
    monkeypatch.setattr(
        file_service,
        "UPLOAD_ROOT",
        tmp_path,
    )

    # 模拟已经登录的用户
    app.dependency_overrides[get_current_user] = (
        lambda: SimpleNamespace(id=1001)
    )

    with TestClient(app) as test_client:
        yield test_client

    # 清除依赖覆盖，避免影响其他测试
    app.dependency_overrides.pop(
        get_current_user,
        None,
    )


def test_upload_txt_success(client, tmp_path):
    """测试正常上传 TXT 文件。"""

    payload = b"Hello enterprise support agent"

    response = client.post(
        "/files/upload",
        files={
            "file": (
                "test.txt",
                payload,
                "text/plain",
            )
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["filename"] == "test.txt"
    assert data["content_type"] == "text/plain"

    # 自动计算文件字节数
    assert data["size_bytes"] == len(payload)

    # 检查文件是否真正保存到本地
    saved_file = (
        tmp_path
        / "1001"
        / f'{data["file_id"]}.txt'
    )

    assert saved_file.exists()
    assert saved_file.read_bytes() == payload

def test_upload_unsupported_file(client):
    """测试不允许的文件类型。"""

    response = client.post(
        "/files/upload",
        files={
            "file": (
                "test.exe",
                b"fake executable",
                "application/octet-stream",
            )
        },
    )

    assert response.status_code == 415


def test_upload_wrong_content_type(client):
    """测试文件扩展名和 MIME 类型不匹配。"""

    response = client.post(
        "/files/upload",
        files={
            "file": (
                "test.txt",
                b"hello",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 415


def test_upload_file_too_large(client, monkeypatch):
    """测试超过文件大小限制。"""

    # 测试中将限制临时调整为 5 字节
    monkeypatch.setattr(
        file_service,
        "MAX_UPLOAD_SIZE",
        5,
    )

    response = client.post(
        "/files/upload",
        files={
            "file": (
                "test.txt",
                b"123456",
                "text/plain",
            )
        },
    )

    assert response.status_code == 413


def test_upload_empty_file(client):
    """测试空文件。"""

    response = client.post(
        "/files/upload",
        files={
            "file": (
                "empty.txt",
                b"",
                "text/plain",
            )
        },
    )

    assert response.status_code == 400


def test_upload_requires_authentication(tmp_path, monkeypatch):
    """测试没有登录不能上传文件。"""

    monkeypatch.setattr(
        file_service,
        "UPLOAD_ROOT",
        tmp_path,
    )

    # 移除身份认证模拟
    app.dependency_overrides.pop(
        get_current_user,
        None,
    )

    with TestClient(app) as test_client:
        response = test_client.post(
            "/files/upload",
            files={
                "file": (
                    "test.txt",
                    b"hello",
                    "text/plain",
                )
            },
        )

    assert response.status_code == 401



def test_upload_rejects_spoofed_pdf(client, tmp_path):
    response = client.post("/files/upload", files={"file": ("fake.pdf", b"not a PDF", "application/pdf")})
    assert response.status_code == 415
    assert not list(tmp_path.rglob("*.pdf"))
    assert not list(tmp_path.rglob("*.part"))



def test_upload_path_isolation(client, tmp_path):
    response = client.post("/files/upload", files={"file": ("../../outside.txt", b"safe", "text/plain")})
    assert response.status_code == 201
    body = response.json()
    assert body["filename"] == "outside.txt"
    assert (tmp_path / "1001" / (body["file_id"] + ".txt")).read_bytes() == b"safe"
    assert not (tmp_path / "outside.txt").exists()
