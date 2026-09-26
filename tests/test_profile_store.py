from __future__ import annotations

from pathlib import Path

import pytest

from app.profiles.store import (
    InvalidProfileNameError,
    ProfileAlreadyExistsError,
    ProfileStore,
)


def test_profile_crud(
    tmp_path: Path,
):
    store = ProfileStore(
        tmp_path / "profiles"
    )

    profile = (
        store.create_template(
            "drawing"
        )
    )

    profile.description = (
        "Dibujo digital y arte."
    )
    profile.search_queries = [
        "digital drawing",
        "art tutorial",
    ]
    profile.topic_signals = [
        "drawing",
        "illustration",
    ]

    store.save(
        profile
    )

    assert (
        store.list_names()
        == ["drawing"]
    )

    loaded = store.load(
        "drawing"
    )

    assert (
        loaded.description
        == "Dibujo digital y arte."
    )
    assert (
        loaded.search_queries
        == [
            "digital drawing",
            "art tutorial",
        ]
    )

    # Rename
    renamed = loaded.model_copy(
        update={
            "name": "art",
        }
    )

    store.save(
        renamed,
        original_name="drawing",
    )

    assert (
        store.list_names()
        == ["art"]
    )

    # Duplicate
    duplicate = store.duplicate(
        "art",
        "art_copy",
    )

    assert (
        duplicate.name
        == "art_copy"
    )
    assert (
        store.list_names()
        == [
            "art",
            "art_copy",
        ]
    )

    store.delete(
        "art_copy"
    )

    assert (
        store.list_names()
        == ["art"]
    )


def test_invalid_profile_names(
    tmp_path: Path,
):
    store = ProfileStore(
        tmp_path / "profiles"
    )

    with pytest.raises(
        InvalidProfileNameError
    ):
        store.create_template(
            "../bad"
        )

    with pytest.raises(
        InvalidProfileNameError
    ):
        store.create_template(
            "bad name"
        )


def test_duplicate_existing_fails(
    tmp_path: Path,
):
    store = ProfileStore(
        tmp_path / "profiles"
    )

    store.save(
        store.create_template(
            "programming"
        )
    )

    with pytest.raises(
        ProfileAlreadyExistsError
    ):
        store.duplicate(
            "programming",
            "programming",
        )
