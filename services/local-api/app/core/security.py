from __future__ import annotations

import base64
import json
import sys
import threading
from pathlib import Path
from typing import Protocol

from app.core.errors import SecretStoreError
from app.core.logging import get_logger

log = get_logger(__name__)

_ENTROPY = b"BattlegroundsStudio/v1"


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None: ...


class MemorySecretStore:
    """Non-persistent store for tests and non-Windows development."""

    def __init__(self, initial: dict[str, str] | None = None) -> None:
        self._data = dict(initial or {})

    def get(self, name: str) -> str | None:
        return self._data.get(name)

    def set(self, name: str, value: str) -> None:
        self._data[name] = value

    def delete(self, name: str) -> None:
        self._data.pop(name, None)


class DpapiSecretStore:
    """Persist secrets encrypted with Windows DPAPI for the current user.

    Only ciphertext is written to disk; another Windows user (or a copied file)
    cannot decrypt it. This keeps credentials out of SQLite and logs.
    """

    def __init__(self, directory: Path) -> None:
        if sys.platform != "win32":
            raise SecretStoreError("DPAPI is only available on Windows")
        self._path = Path(directory) / "secrets.dat"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _load(self) -> dict[str, str]:
        if not self._path.exists():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SecretStoreError("Secret store is unreadable") from exc
        if not isinstance(raw, dict):
            raise SecretStoreError("Secret store is corrupt")
        return {str(k): str(v) for k, v in raw.items()}

    def _save(self, data: dict[str, str]) -> None:
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self._path)

    def get(self, name: str) -> str | None:
        with self._lock:
            blob = self._load().get(name)
        if blob is None:
            return None
        try:
            return _dpapi_unprotect(base64.b64decode(blob)).decode("utf-8")
        except (OSError, ValueError) as exc:
            raise SecretStoreError(f"Cannot decrypt secret {name!r}") from exc

    def set(self, name: str, value: str) -> None:
        blob = base64.b64encode(_dpapi_protect(value.encode("utf-8"))).decode("ascii")
        with self._lock:
            data = self._load()
            data[name] = blob
            self._save(data)

    def delete(self, name: str) -> None:
        with self._lock:
            data = self._load()
            if name in data:
                del data[name]
                self._save(data)


def create_secret_store(directory: Path, *, allow_fallback: bool = True) -> SecretStore:
    if sys.platform == "win32":
        return DpapiSecretStore(directory)
    if not allow_fallback:
        raise SecretStoreError("No secure secret store is available")
    log.warning("secret_store.fallback_memory", reason="non-Windows platform")
    return MemorySecretStore()


# --------------------------------------------------------------------------- DPAPI


if sys.platform == "win32":  # pragma: no cover - exercised on Windows CI/dev
    import ctypes
    from ctypes import wintypes

    class _DataBlob(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32

    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _make_blob(data: bytes) -> tuple[_DataBlob, ctypes.Array[ctypes.c_char]]:
        buffer = ctypes.create_string_buffer(data, len(data))
        blob = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
        return blob, buffer

    def _take_blob(blob: _DataBlob) -> bytes:
        try:
            return ctypes.string_at(blob.pbData, blob.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(blob.pbData, ctypes.c_void_p))

    def _dpapi_protect(data: bytes) -> bytes:
        blob_in, buf_in = _make_blob(data)
        blob_entropy, buf_entropy = _make_blob(_ENTROPY)
        # ``buf_in``/``buf_entropy`` must stay alive until the API call returns.
        blob_out = _DataBlob()
        ok = _crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            "Battlegrounds Studio",
            ctypes.byref(blob_entropy),
            None,
            None,
            0,
            ctypes.byref(blob_out),
        )
        if not ok:
            raise ctypes.WinError()
        return _take_blob(blob_out)

    def _dpapi_unprotect(data: bytes) -> bytes:
        blob_in, buf_in = _make_blob(data)
        blob_entropy, buf_entropy = _make_blob(_ENTROPY)
        # ``buf_in``/``buf_entropy`` must stay alive until the API call returns.
        blob_out = _DataBlob()
        ok = _crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            ctypes.byref(blob_entropy),
            None,
            None,
            0,
            ctypes.byref(blob_out),
        )
        if not ok:
            raise ctypes.WinError()
        return _take_blob(blob_out)

else:  # pragma: no cover - non-Windows fallback

    def _dpapi_protect(data: bytes) -> bytes:
        raise SecretStoreError("DPAPI unavailable")

    def _dpapi_unprotect(data: bytes) -> bytes:
        raise SecretStoreError("DPAPI unavailable")
