"""Private document storage and malware scanning (gap analysis 5.5, G6).

LocalPrivateStorage keeps bytes under MEDICAL_STORAGE_DIR (outside any web root),
addressed only by server-generated keys "<provider_id>/<uuid>"; metadata and the
SHA-256 live in medical_documents. Files are never served directly: only through
short-lived signed URLs (app/security/signing.py) after an authorization check.

An S3-compatible or Azure Blob backend can implement the same three methods; the
choice of object store is an infrastructure decision (see the completion report).

ClamdScanner speaks the clamd INSTREAM protocol. MALWARE_SCAN_MODE=disabled marks
files "not_scanned"; such files can be released only with APP_ENV=development.
"""

from __future__ import annotations

import os
import re
import socket
import struct
from pathlib import Path
from uuid import UUID, uuid4

from app.core.config import Settings, get_settings

_KEY = re.compile(r"^[0-9a-f-]{36}/[0-9a-f-]{36}$")


class StorageError(RuntimeError):
    pass


class LocalPrivateStorage:
    backend = "local"

    def __init__(self, base_dir: Path) -> None:
        self.base = Path(base_dir).resolve()

    def new_key(self, provider_id: UUID) -> str:
        return f"{provider_id}/{uuid4()}"

    def _path(self, key: str) -> Path:
        if not _KEY.fullmatch(key):
            raise StorageError("invalid storage key")
        path = (self.base / key).resolve()
        if self.base not in path.parents:
            raise StorageError("storage key escapes the storage root")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.exists():
            path.unlink()


class DisabledScanner:
    def scan(self, data: bytes) -> str:
        return "not_scanned"


class ClamdScanner:
    def __init__(self, host: str, port: int, timeout: float = 15.0) -> None:
        self.host, self.port, self.timeout = host, port, timeout

    def scan(self, data: bytes) -> str:
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
                sock.sendall(b"zINSTREAM\0")
                for start in range(0, len(data), 8192):
                    chunk = data[start : start + 8192]
                    sock.sendall(struct.pack(">I", len(chunk)) + chunk)
                sock.sendall(struct.pack(">I", 0))
                reply = sock.recv(4096).decode("utf-8", "replace")
        except OSError:
            return "error"
        if reply.rstrip("\0").endswith("OK"):
            return "clean"
        if "FOUND" in reply:
            return "infected"
        return "error"


def get_storage(settings: Settings | None = None) -> LocalPrivateStorage:
    settings = settings or get_settings()
    return LocalPrivateStorage(settings.medical_storage_dir)


def get_scanner(settings: Settings | None = None):
    settings = settings or get_settings()
    if settings.malware_scan_mode == "clamd":
        return ClamdScanner(settings.clamd_host, settings.clamd_port)
    return DisabledScanner()


def releasable_scan_status(scan_status: str, settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    if scan_status == "clean":
        return True
    return scan_status == "not_scanned" and settings.app_env.strip().lower() == "development"
