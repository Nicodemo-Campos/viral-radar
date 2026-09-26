from __future__ import annotations

from pathlib import Path

from app.config import (
    AppPreferences,
    SettingsStore,
)


def test_preferences_round_trip(
    tmp_path: Path,
):
    store = SettingsStore(
        tmp_path / "config"
    )

    expected = AppPreferences(
        ai_provider="ollama",
        ollama_base_url="http://127.0.0.1:11434",
        ollama_model="test-model:1b",
        remember_filters=False,
    )

    store.save_preferences(
        expected
    )

    loaded = store.load_preferences()

    assert loaded == expected


def test_ui_state_round_trip(
    tmp_path: Path,
):
    store = SettingsStore(
        tmp_path / "config"
    )

    state = {
        "profile": "programming",
        "scheduler_enabled": True,
        "scheduler_interval": 60,
        "filters": {
            "state": "rising",
            "min_viral": 50,
        },
    }

    store.save_ui_state(
        state
    )

    assert (
        store.load_ui_state()
        == state
    )


def test_corrupted_json_falls_back(
    tmp_path: Path,
):
    store = SettingsStore(
        tmp_path / "config"
    )

    store.settings_path.write_text(
        "{not-json",
        encoding="utf-8",
    )

    loaded = store.load_preferences()

    assert loaded.ai_provider == "ollama"
    assert loaded.remember_filters is True
