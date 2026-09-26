from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path


APP_NAME = "ViralRadar"


def is_frozen() -> bool:
    return bool(
        getattr(
            sys,
            "frozen",
            False,
        )
    )


def application_root() -> Path:
    """
    Desarrollo:
        raíz del proyecto (cwd)

    PyInstaller onedir:
        carpeta donde vive ViralRadar.exe
    """
    if is_frozen():
        return (
            Path(
                sys.executable
            )
            .resolve()
            .parent
        )

    return Path.cwd().resolve()


def resource_root() -> Path:
    """
    PyInstaller expone datos empaquetados en sys._MEIPASS.
    En desarrollo usamos la raíz del proyecto.
    """
    frozen_root = getattr(
        sys,
        "_MEIPASS",
        None,
    )

    if frozen_root:
        return Path(
            frozen_root
        )

    return application_root()


def user_root() -> Path:
    override = os.getenv(
        "VIRAL_RADAR_CONFIG_DIR",
        "",
    ).strip()

    if override:
        return Path(
            override
        ).expanduser()

    if os.name == "nt":
        local = os.getenv(
            "LOCALAPPDATA",
            "",
        ).strip()

        if local:
            return (
                Path(local)
                / APP_NAME
            )

    xdg = os.getenv(
        "XDG_CONFIG_HOME",
        "",
    ).strip()

    if xdg:
        return (
            Path(xdg)
            / "viral-radar"
        )

    return (
        Path.home()
        / ".config"
        / "viral-radar"
    )


def data_dir() -> Path:
    return user_root() / "data"


def database_path() -> Path:
    return data_dir() / "viral.db"


def profiles_dir() -> Path:
    return user_root() / "profiles"


def models_dir() -> Path:
    return user_root() / "models"


def logs_dir() -> Path:
    return user_root() / "logs"


def backups_dir() -> Path:
    return user_root() / "backups"


def managed_runtime_dir() -> Path:
    """
    Runtime oficial instalado junto al programa.
    El usuario no necesita permisos de escritura aquí.
    """
    return application_root() / "runtime"


def default_profiles_dir() -> Path:
    return (
        resource_root()
        / "resources"
        / "default_profiles"
    )


@dataclass(frozen=True)
class LayoutReport:
    created: tuple[str, ...]
    imported_db: bool
    imported_profiles: tuple[str, ...]


def _seed_default_profiles() -> list[str]:
    source = default_profiles_dir()
    target = profiles_dir()

    if not source.exists():
        return []

    copied: list[str] = []

    for src in source.glob(
        "*.yaml"
    ):
        dst = target / src.name

        if dst.exists():
            continue

        shutil.copy2(
            src,
            dst,
        )

        copied.append(
            src.stem
        )

    return copied


def _migrate_development_project() -> tuple[
    bool,
    list[str],
]:
    """
    Migración automática SOLO desde la carpeta de desarrollo actual.

    Esto permite aplicar V0.15 al proyecto existente, ejecutarlo una vez
    con Python y mover silenciosamente DB + perfiles a LocalAppData.

    No copia modelos GGUF de varios GB.
    """
    if is_frozen():
        return (
            False,
            [],
        )

    root = application_root()
    imported_db = False
    imported_profiles: list[
        str
    ] = []

    old_db = (
        root
        / "data"
        / "viral.db"
    )

    new_db = database_path()

    if (
        old_db.exists()
        and not new_db.exists()
        and old_db.resolve()
        != new_db.resolve()
    ):
        new_db.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        shutil.copy2(
            old_db,
            new_db,
        )

        imported_db = True

    old_profiles = (
        root
        / "profiles"
    )

    if old_profiles.exists():
        for src in old_profiles.glob(
            "*.yaml"
        ):
            dst = (
                profiles_dir()
                / src.name
            )

            if dst.exists():
                continue

            shutil.copy2(
                src,
                dst,
            )

            imported_profiles.append(
                src.stem
            )

    return (
        imported_db,
        imported_profiles,
    )


def ensure_user_layout(
    *,
    migrate_development: bool = True,
) -> LayoutReport:
    created: list[str] = []

    for directory in (
        user_root(),
        data_dir(),
        profiles_dir(),
        models_dir(),
        logs_dir(),
        backups_dir(),
    ):
        existed = (
            directory.exists()
        )

        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        if not existed:
            created.append(
                str(directory)
            )

    imported_db = False
    imported_profiles: list[
        str
    ] = []

    if migrate_development:
        (
            imported_db,
            imported_profiles,
        ) = (
            _migrate_development_project()
        )

    for profile in _seed_default_profiles():
        if (
            profile
            not in imported_profiles
        ):
            imported_profiles.append(
                profile
            )

    return LayoutReport(
        created=tuple(
            created
        ),
        imported_db=(
            imported_db
        ),
        imported_profiles=tuple(
            imported_profiles
        ),
    )
