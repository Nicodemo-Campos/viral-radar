from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from app.paths import models_dir


QWEN_MODEL_NAME = (
    "Qwen3-1.7B-Q4_K_M.gguf"
)

QWEN_MODEL_URL = (
    "https://huggingface.co/"
    "ggml-org/Qwen3-1.7B-GGUF/"
    "resolve/main/"
    "Qwen3-1.7B-Q4_K_M.gguf"
    "?download=true"
)

QWEN_MODEL_SHA256 = (
    "d2387ca2dbfee2ffabce7120d3770dad"
    "ca0b293052bc2f0e138fdc940d9bc7b5"
)

QWEN_MODEL_LABEL = (
    "Qwen3 1.7B Q4_K_M"
)


class DownloadCancelledError(
    RuntimeError
):
    pass


class ModelVerificationError(
    RuntimeError
):
    pass


@dataclass(frozen=True)
class ModelDownloadResult:
    path: Path
    size_bytes: int
    sha256: str


def managed_model_path() -> Path:
    return (
        models_dir()
        / QWEN_MODEL_NAME
    )


def model_is_installed() -> bool:
    path = managed_model_path()

    return (
        path.exists()
        and path.is_file()
        and path.stat().st_size > 0
    )


def sha256_file(
    path: Path,
    *,
    chunk_size: int = 4 * 1024 * 1024,
) -> str:
    digest = hashlib.sha256()

    with path.open(
        "rb"
    ) as handle:
        while True:
            chunk = handle.read(
                chunk_size
            )

            if not chunk:
                break

            digest.update(
                chunk
            )

    return digest.hexdigest()


def download_recommended_model(
    *,
    progress: Callable[
        [int, int | None],
        None,
    ] | None = None,
    cancel_event: threading.Event | None = None,
    timeout: float = 60.0,
) -> ModelDownloadResult:
    """
    Descarga reanudable.

    Escribe primero:
        *.gguf.part

    Solo cuando SHA256 coincide:
        -> Qwen3-1.7B-Q4_K_M.gguf
    """
    target = (
        managed_model_path()
    )

    target.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    part = target.with_suffix(
        target.suffix
        + ".part"
    )

    existing = (
        part.stat().st_size
        if part.exists()
        else 0
    )

    headers = {}

    if existing > 0:
        headers[
            "Range"
        ] = (
            f"bytes={existing}-"
        )

    with httpx.Client(
        follow_redirects=True,
        timeout=httpx.Timeout(
            timeout,
            connect=20.0,
        ),
    ) as client:
        with client.stream(
            "GET",
            QWEN_MODEL_URL,
            headers=headers,
        ) as response:
            response.raise_for_status()

            # Si pedimos Range pero el host contestó 200,
            # debemos empezar de cero.
            append = (
                existing > 0
                and response.status_code == 206
            )

            if not append:
                existing = 0

            total: int | None = None

            content_range = (
                response.headers.get(
                    "Content-Range"
                )
            )

            if content_range and "/" in content_range:
                try:
                    total = int(
                        content_range.rsplit(
                            "/",
                            1,
                        )[1]
                    )
                except ValueError:
                    total = None

            if total is None:
                content_length = (
                    response.headers.get(
                        "Content-Length"
                    )
                )

                if content_length:
                    try:
                        total = (
                            existing
                            + int(
                                content_length
                            )
                        )
                    except ValueError:
                        total = None

            mode = (
                "ab"
                if append
                else "wb"
            )

            downloaded = (
                existing
            )

            if progress:
                progress(
                    downloaded,
                    total,
                )

            with part.open(
                mode
            ) as handle:
                for chunk in response.iter_bytes(
                    chunk_size=1024 * 1024
                ):
                    if (
                        cancel_event
                        and cancel_event.is_set()
                    ):
                        raise DownloadCancelledError(
                            "Descarga cancelada."
                        )

                    handle.write(
                        chunk
                    )

                    downloaded += len(
                        chunk
                    )

                    if progress:
                        progress(
                            downloaded,
                            total,
                        )

    if (
        cancel_event
        and cancel_event.is_set()
    ):
        raise DownloadCancelledError(
            "Descarga cancelada."
        )

    actual = sha256_file(
        part
    )

    if (
        actual.lower()
        != QWEN_MODEL_SHA256.lower()
    ):
        raise ModelVerificationError(
            "El SHA256 del modelo descargado no coincide. "
            "El archivo .part se conserva para diagnóstico."
        )

    part.replace(
        target
    )

    return ModelDownloadResult(
        path=target,
        size_bytes=target.stat().st_size,
        sha256=actual,
    )
