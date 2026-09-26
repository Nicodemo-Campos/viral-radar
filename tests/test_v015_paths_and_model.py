from __future__ import annotations

import hashlib
from pathlib import Path

from app.ai import model_manager
from app.paths import (
    database_path,
    ensure_user_layout,
    profiles_dir,
    user_root,
)


def test_user_layout_and_dev_migration(
    tmp_path: Path,
    monkeypatch,
):
    project = (
        tmp_path
        / "project"
    )

    project.mkdir()

    old_data = (
        project
        / "data"
    )
    old_data.mkdir()

    (
        old_data
        / "viral.db"
    ).write_bytes(
        b"fake-db"
    )

    old_profiles = (
        project
        / "profiles"
    )
    old_profiles.mkdir()

    (
        old_profiles
        / "minecraft.yaml"
    ).write_text(
        "name: minecraft\n"
        "description: Minecraft\n",
        encoding="utf-8",
    )

    appdata = (
        tmp_path
        / "appdata"
    )

    monkeypatch.setenv(
        "VIRAL_RADAR_CONFIG_DIR",
        str(appdata),
    )

    monkeypatch.chdir(
        project
    )

    report = ensure_user_layout(
        migrate_development=True
    )

    assert report.imported_db is True
    assert (
        database_path()
        .read_bytes()
        == b"fake-db"
    )

    assert (
        profiles_dir()
        / "minecraft.yaml"
    ).exists()


def test_managed_model_path_is_in_user_root(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setenv(
        "VIRAL_RADAR_CONFIG_DIR",
        str(
            tmp_path
            / "vr"
        ),
    )

    path = (
        model_manager
        .managed_model_path()
    )

    assert (
        user_root()
        in path.parents
    )

    assert (
        path.name
        == "Qwen3-1.7B-Q4_K_M.gguf"
    )


def test_sha256_file(
    tmp_path: Path,
):
    path = (
        tmp_path
        / "x.bin"
    )

    data = b"viral-radar"
    path.write_bytes(
        data
    )

    expected = (
        hashlib.sha256(
            data
        )
        .hexdigest()
    )

    assert (
        model_manager
        .sha256_file(
            path
        )
        == expected
    )
