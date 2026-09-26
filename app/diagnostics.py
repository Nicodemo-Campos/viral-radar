from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime
from pathlib import Path

import httpx

from app.config import (
    Settings,
    SettingsStore,
)
from app.storage.sqlite import SQLiteRepository


_LOGGING_CONFIGURED = False


def logs_dir() -> Path:
    store = SettingsStore()
    path = (
        store.config_dir
        / "logs"
    )
    path.mkdir(
        parents=True,
        exist_ok=True,
    )
    return path


def backups_dir() -> Path:
    store = SettingsStore()
    path = (
        store.config_dir
        / "backups"
    )
    path.mkdir(
        parents=True,
        exist_ok=True,
    )
    return path


def configure_logging() -> Path:
    global _LOGGING_CONFIGURED

    path = (
        logs_dir()
        / "viral-radar.log"
    )

    if _LOGGING_CONFIGURED:
        return path

    root = logging.getLogger()
    root.setLevel(
        logging.INFO
    )

    # Evita duplicar handlers si main() se llama dos veces en tests.
    already = any(
        isinstance(
            handler,
            RotatingFileHandler,
        )
        and getattr(
            handler,
            "baseFilename",
            "",
        ) == str(
            path.resolve()
        )
        for handler in root.handlers
    )

    if not already:
        handler = RotatingFileHandler(
            path,
            maxBytes=2_000_000,
            backupCount=5,
            encoding="utf-8",
        )

        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)s | "
                "%(name)s | %(message)s"
            )
        )

        root.addHandler(
            handler
        )

    _LOGGING_CONFIGURED = True

    logging.getLogger(
        __name__
    ).info(
        "Logging initialized path=%s",
        path,
    )

    return path


async def _youtube_health(
    settings: Settings,
) -> dict:
    if not settings.youtube_api_key:
        return {
            "level": "error",
            "title": "YouTube API",
            "message": (
                "No hay API key configurada."
            ),
        }

    try:
        async with httpx.AsyncClient(
            timeout=10.0
        ) as client:
            response = await client.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={
                    "part": "id",
                    "id": "dQw4w9WgXcQ",
                    "key": settings.youtube_api_key,
                },
            )
    except httpx.RequestError as exc:
        return {
            "level": "error",
            "title": "YouTube API",
            "message": (
                "Sin conexión: "
                + str(exc)
            ),
        }

    if response.is_success:
        return {
            "level": "ok",
            "title": "YouTube API",
            "message": (
                "Disponible · videos.list respondió correctamente."
            ),
        }

    detail = ""

    try:
        payload = response.json()
        detail = str(
            payload.get(
                "error",
                {},
            ).get(
                "message",
                "",
            )
        )
    except Exception:
        detail = (
            response.text[:180]
        )

    return {
        "level": "error",
        "title": "YouTube API",
        "message": (
            f"HTTP {response.status_code} · "
            f"{detail or 'Revisa la API key.'}"
        ),
    }


async def _ai_health(
    settings: Settings,
) -> dict:
    if (
        settings.ai_provider
        == "embedded"
    ):
        from app.ai.llama_runtime import (
            global_runtime_status,
            resolve_gguf_model,
            resolve_llama_server,
        )

        server = resolve_llama_server(
            settings.embedded_runtime_path
        )
        model = resolve_gguf_model(
            settings.embedded_model_path
        )

        if server is None:
            return {
                "level": "error",
                "title": "IA",
                "message": (
                    "IA integrada seleccionada, pero llama-server "
                    "no fue encontrado."
                ),
            }

        if model is None:
            return {
                "level": "error",
                "title": "IA",
                "message": (
                    "IA integrada seleccionada, pero no hay "
                    "modelo GGUF configurado."
                ),
            }

        status = global_runtime_status()

        return {
            "level": "ok",
            "title": "IA",
            "message": (
                "GGUF configurado · "
                f"{model.name}"
                + (
                    " · runtime cargado"
                    if status.get("running")
                    else " · se cargará al usar IA"
                )
            ),
        }

    if (
        settings.ai_provider
        != "ollama"
    ):
        return {
            "level": "error",
            "title": "IA",
            "message": (
                f"Proveedor desconocido: {settings.ai_provider}"
            ),
        }

    try:
        async with httpx.AsyncClient(
            timeout=8.0
        ) as client:
            response = await client.get(
                (
                    settings.ollama_base_url
                    .rstrip("/")
                    + "/api/tags"
                )
            )
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:
        return {
            "level": "error",
            "title": "IA",
            "message": (
                "Ollama no responde · "
                + str(exc)
            ),
        }

    names = {
        str(
            item.get(
                "name",
                "",
            )
        )
        for item
        in payload.get(
            "models",
            [],
        )
    }

    if (
        settings.ollama_model
        not in names
    ):
        return {
            "level": "warn",
            "title": "IA",
            "message": (
                "Ollama conectado, pero el modelo "
                f"'{settings.ollama_model}' no aparece instalado."
            ),
        }

    return {
        "level": "ok",
        "title": "IA",
        "message": (
            "Ollama conectado · "
            f"{settings.ollama_model}"
        ),
    }


def _database_health(
    settings: Settings,
) -> dict:
    try:
        repository = SQLiteRepository(
            settings.db_path
        )
    except Exception as exc:
        return {
            "level": "error",
            "title": "SQLite",
            "message": (
                "No pude abrir la base · "
                + str(exc)
            ),
        }

    try:
        ok, detail = (
            repository.quick_check()
        )
        stats = (
            repository.database_stats()
        )
    finally:
        repository.close()

    if not ok:
        return {
            "level": "error",
            "title": "SQLite",
            "message": (
                "quick_check falló · "
                + detail
            ),
        }

    tables = stats[
        "tables"
    ]

    snapshots = (
        tables.get(
            "metric_snapshots"
        )
    )

    videos = (
        tables.get(
            "videos"
        )
    )

    size_mb = (
        stats["size_bytes"]
        / (
            1024
            * 1024
        )
    )

    return {
        "level": "ok",
        "title": "SQLite",
        "message": (
            f"Integridad OK · {videos or 0} videos · "
            f"{snapshots or 0} snapshots · {size_mb:.1f} MB · "
            f"schema v{stats['user_version']}"
        ),
    }


async def run_health_checks() -> dict:
    settings = (
        Settings.load()
    )

    youtube = await _youtube_health(
        settings
    )

    ai = await _ai_health(
        settings
    )

    database = _database_health(
        settings
    )

    return {
        "youtube": youtube,
        "ai": ai,
        "database": database,
        "log_path": str(
            configure_logging()
        ),
        "backup_dir": str(
            backups_dir()
        ),
    }


def create_database_backup() -> dict:
    settings = (
        Settings.load()
    )

    if not settings.db_path.exists():
        return {
            "ok": False,
            "message": (
                "La base de datos todavía no existe."
            ),
        }

    timestamp = (
        datetime.now()
        .strftime(
            "%Y%m%d-%H%M%S"
        )
    )

    target = (
        backups_dir()
        / (
            "viral-"
            + timestamp
            + ".db"
        )
    )

    repository = SQLiteRepository(
        settings.db_path
    )

    try:
        repository.backup_to(
            target
        )
    finally:
        repository.close()

    return {
        "ok": True,
        "message": (
            "Backup creado correctamente."
        ),
        "path": str(
            target
        ),
    }
