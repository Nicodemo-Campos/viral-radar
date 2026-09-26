from __future__ import annotations

import ctypes
import os
from ctypes import wintypes


CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168

TARGET_YOUTUBE_API = "ViralRadar:youtube_api_key"
USERNAME_YOUTUBE_API = "youtube_api_key"


class WindowsCredentialError(RuntimeError):
    pass


class _CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


def _ensure_windows() -> None:
    if os.name != "nt":
        raise WindowsCredentialError(
            "Windows Credential Manager solo está disponible en Windows."
        )


def _api():
    _ensure_windows()
    advapi32 = ctypes.WinDLL("Advapi32.dll", use_last_error=True)

    advapi32.CredReadW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_CREDENTIALW)),
    ]
    advapi32.CredReadW.restype = wintypes.BOOL

    advapi32.CredWriteW.argtypes = [
        ctypes.POINTER(_CREDENTIALW),
        wintypes.DWORD,
    ]
    advapi32.CredWriteW.restype = wintypes.BOOL

    advapi32.CredDeleteW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    advapi32.CredDeleteW.restype = wintypes.BOOL

    advapi32.CredFree.argtypes = [ctypes.c_void_p]
    advapi32.CredFree.restype = None

    return advapi32


def read_secret(target: str) -> str:
    api = _api()
    pointer = ctypes.POINTER(_CREDENTIALW)()

    ok = api.CredReadW(
        target,
        CRED_TYPE_GENERIC,
        0,
        ctypes.byref(pointer),
    )

    if not ok:
        error = ctypes.get_last_error()
        if error == ERROR_NOT_FOUND:
            return ""
        raise WindowsCredentialError(
            f"CredReadW falló (Windows error {error})."
        )

    try:
        credential = pointer.contents
        size = int(credential.CredentialBlobSize)

        if size <= 0 or not credential.CredentialBlob:
            return ""

        raw = ctypes.string_at(
            credential.CredentialBlob,
            size,
        )

        try:
            return raw.decode("utf-16-le").strip("\x00")
        except UnicodeDecodeError:
            return raw.decode("utf-8", errors="strict").strip("\x00")
    finally:
        api.CredFree(pointer)


def write_secret(
    target: str,
    username: str,
    secret: str,
) -> None:
    api = _api()
    secret = secret.strip()

    if not secret:
        delete_secret(target)
        return

    raw = secret.encode("utf-16-le")
    blob = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)

    credential = _CREDENTIALW()
    credential.Flags = 0
    credential.Type = CRED_TYPE_GENERIC
    credential.TargetName = target
    credential.Comment = "Viral Radar YouTube API key"
    credential.CredentialBlobSize = len(raw)
    credential.CredentialBlob = ctypes.cast(
        blob,
        ctypes.POINTER(ctypes.c_ubyte),
    )
    credential.Persist = CRED_PERSIST_LOCAL_MACHINE
    credential.AttributeCount = 0
    credential.Attributes = None
    credential.TargetAlias = None
    credential.UserName = username

    ok = api.CredWriteW(ctypes.byref(credential), 0)

    if not ok:
        error = ctypes.get_last_error()
        raise WindowsCredentialError(
            f"CredWriteW falló (Windows error {error})."
        )


def delete_secret(target: str) -> None:
    api = _api()
    ok = api.CredDeleteW(
        target,
        CRED_TYPE_GENERIC,
        0,
    )

    if ok:
        return

    error = ctypes.get_last_error()
    if error == ERROR_NOT_FOUND:
        return

    raise WindowsCredentialError(
        f"CredDeleteW falló (Windows error {error})."
    )


def read_youtube_api_key() -> str:
    return read_secret(TARGET_YOUTUBE_API).strip()


def write_youtube_api_key(api_key: str) -> None:
    write_secret(
        TARGET_YOUTUBE_API,
        USERNAME_YOUTUBE_API,
        api_key,
    )


def delete_youtube_api_key() -> None:
    delete_secret(TARGET_YOUTUBE_API)
