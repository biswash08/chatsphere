"""Local-disk attachment storage.

Files are stored under ``settings.media_root`` using an opaque, per-conversation
key. Bytes are never served statically; downloads always go through an
authorised API endpoint.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import anyio
from fastapi import UploadFile

from app.core.config import get_settings
from app.core.exceptions import BadRequestError


class LocalStorage:
    """Saves and removes attachment bytes on the local filesystem."""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or get_settings().media_root)

    def build_key(self, conversation_id: UUID, filename: str | None) -> tuple[str, str]:
        """Return ``(storage_key, safe_file_name)`` for an upload."""
        original = (filename or "upload").replace("\x00", "").strip() or "upload"
        file_name = Path(original).name[:255] or "upload"
        suffix = Path(file_name).suffix[:16]
        storage_key = f"{conversation_id}/{uuid4().hex}{suffix}"
        return storage_key, file_name

    def path_for(self, storage_key: str) -> Path:
        root = self.root.resolve()
        path = (root / storage_key).resolve()
        try:
            path.relative_to(root)
        except ValueError as exc:  # pragma: no cover - defensive
            raise BadRequestError("Invalid attachment storage key.") from exc
        return path

    async def save(self, storage_key: str, upload: UploadFile) -> int:
        """Persist the upload and return its size in bytes."""
        data = await upload.read()
        if not data:
            raise BadRequestError("The uploaded file is empty.")
        limit = get_settings().max_upload_size_bytes
        if len(data) > limit:
            raise BadRequestError(f"The uploaded file exceeds the maximum size of {limit} bytes.")
        path = self.path_for(storage_key)
        await anyio.to_thread.run_sync(self._write, path, data)
        return len(data)

    async def delete(self, storage_key: str) -> None:
        path = self.path_for(storage_key)
        if path.exists():
            await anyio.to_thread.run_sync(path.unlink)

    @staticmethod
    def _write(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
