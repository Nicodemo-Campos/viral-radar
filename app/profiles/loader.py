from __future__ import annotations

from pathlib import Path

from app.paths import profiles_dir as default_profiles_dir
from app.profiles.models import SearchProfile
from app.profiles.store import (
    ProfileStore,
    ProfileStoreError,
)


class ProfileNotFoundError(
    FileNotFoundError
):
    pass


def load_profile(
    name: str,
    profiles_dir: Path | None = None,
) -> SearchProfile:
    store = ProfileStore(
        profiles_dir
        if profiles_dir is not None
        else default_profiles_dir()
    )

    try:
        return store.load(
            name
        )
    except ProfileStoreError as exc:
        raise ProfileNotFoundError(
            str(exc)
        ) from exc


def list_profiles(
    profiles_dir: Path | None = None,
) -> list[str]:
    store = ProfileStore(
        profiles_dir
        if profiles_dir is not None
        else default_profiles_dir()
    )

    return store.list_names()
