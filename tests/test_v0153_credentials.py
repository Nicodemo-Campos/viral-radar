from __future__ import annotations

from app import config
from app.config import SettingsStore
from app.security import windows_credentials
from app.security.windows_credentials import (
    TARGET_YOUTUBE_API,
    USERNAME_YOUTUBE_API,
)


def test_windows_credential_identity_is_stable():
    assert TARGET_YOUTUBE_API == "ViralRadar:youtube_api_key"
    assert USERNAME_YOUTUBE_API == "youtube_api_key"


def test_windows_module_is_importable_cross_platform():
    assert isinstance(TARGET_YOUTUBE_API, str)


def test_settings_store_prefers_native_windows_credentials(
    tmp_path,
    monkeypatch,
):
    store = SettingsStore(
        config_dir=tmp_path
    )

    monkeypatch.setattr(
        config.os,
        "name",
        "nt",
        raising=False,
    )
    monkeypatch.setattr(
        windows_credentials,
        "read_youtube_api_key",
        lambda: "native-test-key",
    )

    assert (
        store.load_youtube_api_key()
        == "native-test-key"
    )


def test_settings_store_saves_with_native_windows_credentials(
    tmp_path,
    monkeypatch,
):
    store = SettingsStore(
        config_dir=tmp_path
    )

    captured = {}

    monkeypatch.setattr(
        config.os,
        "name",
        "nt",
        raising=False,
    )
    monkeypatch.setattr(
        windows_credentials,
        "write_youtube_api_key",
        lambda value: captured.setdefault(
            "value",
            value,
        ),
    )

    store.save_youtube_api_key(
        "  api-test-key  "
    )

    assert captured["value"] == "api-test-key"


def test_windows_save_clears_legacy_keyring_credential(
    tmp_path,
    monkeypatch,
):
    store = SettingsStore(
        config_dir=tmp_path
    )

    deleted = []

    class LegacyKeyring:
        @staticmethod
        def delete_password(
            service,
            username,
        ):
            deleted.append(
                (service, username)
            )

    monkeypatch.setattr(
        config.os,
        "name",
        "nt",
        raising=False,
    )
    monkeypatch.setattr(
        windows_credentials,
        "write_youtube_api_key",
        lambda value: None,
    )
    monkeypatch.setattr(
        store,
        "_keyring_module",
        lambda: LegacyKeyring,
    )

    store.save_youtube_api_key(
        "api-test-key"
    )

    assert deleted == [
        (
            config.KEYRING_SERVICE,
            config.KEYRING_YOUTUBE_USER,
        )
    ]
