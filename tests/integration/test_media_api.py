"""Integration tests for attachment upload, download and validation."""

from __future__ import annotations

import uuid

import pytest
from app.core.config import get_settings

API = "/api/v1"
PASSWORD = "StrongPass123"


def _unique(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:10]}"


@pytest.fixture
def media_root(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "media_root", str(tmp_path))
    return tmp_path


async def _user(client, username: str) -> tuple[str, dict[str, str]]:
    registration = await client.post(
        f"{API}/auth/register",
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": PASSWORD,
        },
    )
    assert registration.status_code == 201, registration.text
    user_id = registration.json()["data"]["id"]

    login = await client.post(
        f"{API}/auth/login",
        json={"identifier": username, "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return user_id, {"Authorization": f"Bearer {login.json()['data']['access_token']}"}


async def _direct(client, headers: dict, target_id: str) -> str:
    response = await client.post(
        f"{API}/conversations/direct", json={"user_id": target_id}, headers=headers
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["data"]["id"]


async def test_upload_and_download_attachment(api_client, media_root) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)

    content = b"\x89PNG\r\n\x1a\nfake-image-bytes"
    uploaded = await api_client.post(
        f"{API}/conversations/{conversation_id}/messages/attachments",
        files={"file": ("photo.png", content, "image/png")},
        data={"caption": "A tiny diagram"},
        headers=alice_headers,
    )
    assert uploaded.status_code == 201, uploaded.text
    message = uploaded.json()["data"]
    assert message["message_type"] == "image"
    assert message["content"] == "A tiny diagram"
    assert len(message["attachments"]) == 1
    attachment = message["attachments"][0]
    assert attachment["file_name"] == "photo.png"
    assert attachment["mime_type"] == "image/png"
    assert attachment["file_size"] == len(content)
    assert attachment["download_url"] == f"{API}/attachments/{attachment['id']}"
    assert list(media_root.rglob("*"))

    downloaded = await api_client.get(attachment["download_url"], headers=bob_headers)
    assert downloaded.status_code == 200
    assert downloaded.content == content
    assert downloaded.headers["content-type"].startswith("image/png")

    history = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages", headers=bob_headers
    )
    item = history.json()["data"]["items"][0]
    assert item["attachments"][0]["id"] == attachment["id"]

    _, intruder_headers = await _user(api_client, _unique("intruder"))
    forbidden = await api_client.get(attachment["download_url"], headers=intruder_headers)
    assert forbidden.status_code == 404


async def test_attachment_upload_requires_membership(api_client, media_root) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, _ = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)
    _, intruder_headers = await _user(api_client, _unique("intruder"))

    response = await api_client.post(
        f"{API}/conversations/{conversation_id}/messages/attachments",
        files={"file": ("note.txt", b"hello", "text/plain")},
        headers=intruder_headers,
    )
    assert response.status_code == 404


async def test_rejects_empty_and_oversized_uploads(api_client, media_root, monkeypatch) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, _ = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)

    monkeypatch.setattr(get_settings(), "max_upload_size_bytes", 4)

    oversized = await api_client.post(
        f"{API}/conversations/{conversation_id}/messages/attachments",
        files={"file": ("big.bin", b"12345", "application/octet-stream")},
        headers=alice_headers,
    )
    assert oversized.status_code == 400

    empty = await api_client.post(
        f"{API}/conversations/{conversation_id}/messages/attachments",
        files={"file": ("empty.bin", b"", "application/octet-stream")},
        headers=alice_headers,
    )
    assert empty.status_code == 400

    leftover = [path for path in media_root.rglob("*") if path.is_file()]
    assert leftover == []
