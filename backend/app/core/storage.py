"""Storage abstraction (local private disk + S3-compatible adapter hook)."""

from __future__ import annotations

import hashlib
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

from app.core.config import get_settings


class StorageBackend(ABC):
    @abstractmethod
    def save_bytes(self, data: bytes, extension: str) -> tuple[str, str]:
        """Store raw bytes safely and return (storage_key, sha256_hex)."""

    @abstractmethod
    def read_bytes(self, storage_key: str) -> bytes:
        """Read stored bytes by server-generated storage key."""

    @abstractmethod
    def get_local_path(self, storage_key: str) -> Path:
        """Resolve a verified local path inside the private storage root."""

    @abstractmethod
    def delete(self, storage_key: str) -> None:
        """Delete a stored object if it exists."""


class LocalStorageBackend(StorageBackend):
    """Stores uploaded files outside web roots under server-generated UUID keys."""

    def __init__(self, root_dir: Path | None = None) -> None:
        self.root_dir = (root_dir or get_settings().storage_path).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, storage_key: str) -> Path:
        # Reject any path traversal attempts
        if ".." in storage_key or storage_key.startswith("/") or "\\" in storage_key:
            raise ValueError("Invalid storage key")
        resolved = (self.root_dir / storage_key).resolve()
        if not str(resolved).startswith(str(self.root_dir)):
            raise ValueError("Storage key escaped root directory")
        return resolved

    def save_bytes(self, data: bytes, extension: str) -> tuple[str, str]:
        sha256 = hashlib.sha256(data).hexdigest()
        clean_ext = "".join(ch for ch in extension.lower() if ch.isalnum())[:10]
        prefix = sha256[:2]
        filename = f"{uuid.uuid4().hex}.{clean_ext}" if clean_ext else uuid.uuid4().hex
        storage_key = f"{prefix}/{filename}"
        dest = self._safe_resolve(storage_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return storage_key, sha256

    def read_bytes(self, storage_key: str) -> bytes:
        path = self._safe_resolve(storage_key)
        return path.read_bytes()

    def get_local_path(self, storage_key: str) -> Path:
        return self._safe_resolve(storage_key)

    def delete(self, storage_key: str) -> None:
        path = self._safe_resolve(storage_key)
        if path.exists():
            path.unlink()


def get_storage() -> StorageBackend:
    settings = get_settings()
    # Local storage is the default; an S3 adapter can plug in here via STORAGE_BACKEND=s3
    return LocalStorageBackend(settings.storage_path)
