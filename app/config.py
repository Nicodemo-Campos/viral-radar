from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from app.paths import database_path, is_frozen, user_root

# .env sigue siendo cómodo para desarrollo, pero un build empaquetado
# jamás intenta cargarlo.
if not is_frozen():
    load_dotenv()


APP_NAME = "ViralRadar"
KEYRING_SERVICE = "ViralRadar"
KEYRING_YOUTUBE_USER = "youtube_api_key"
SETTINGS_VERSION = 2


def _default_config_dir() -> Path:
    return user_root()


@dataclass
class AppPreferences:
    ai_provider: str = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma3:4b"

    embedded_runtime_path: str = ""
    embedded_model_path: str = ""
    embedded_ctx_size: int = 4096
    embedded_threads: int = 0
    embedded_gpu_layers: str = "auto"

    remember_filters: bool = True


class SettingsStore:
    """
    Preferencias no sensibles -> JSON local de la aplicación.
    API key -> almacén de credenciales del sistema mediante keyring.

    En Windows, keyring usa normalmente Windows Credential Manager.
    """

    def __init__(
        self,
        config_dir: Path | None = None,
    ):
        self.config_dir = (
            config_dir
            if config_dir is not None
            else _default_config_dir()
        )

        self.config_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.settings_path = (
            self.config_dir
            / "settings.json"
        )

    def _default_preferences(self) -> AppPreferences:
        return AppPreferences(
            ai_provider=(
                os.getenv(
                    "VIRAL_RADAR_AI_PROVIDER",
                    "ollama",
                ).strip()
                or "ollama"
            ),
            ollama_base_url=(
                os.getenv(
                    "OLLAMA_BASE_URL",
                    "http://localhost:11434",
                ).strip().rstrip("/")
                or "http://localhost:11434"
            ),
            ollama_model=(
                os.getenv(
                    "OLLAMA_MODEL",
                    "gemma3:4b",
                ).strip()
                or "gemma3:4b"
            ),
            embedded_runtime_path=(
                os.getenv(
                    "VIRAL_RADAR_LLAMA_SERVER",
                    "",
                ).strip()
            ),
            embedded_model_path=(
                os.getenv(
                    "VIRAL_RADAR_GGUF_MODEL",
                    "",
                ).strip()
            ),
            embedded_ctx_size=max(
                1024,
                int(
                    os.getenv(
                        "VIRAL_RADAR_GGUF_CTX",
                        "4096",
                    )
                    or 4096
                ),
            ),
            embedded_threads=max(
                0,
                int(
                    os.getenv(
                        "VIRAL_RADAR_GGUF_THREADS",
                        "0",
                    )
                    or 0
                ),
            ),
            embedded_gpu_layers=(
                os.getenv(
                    "VIRAL_RADAR_GGUF_GPU_LAYERS",
                    "auto",
                ).strip()
                or "auto"
            ),
            remember_filters=True,
        )

    def _default_document(self) -> dict[str, Any]:
        return {
            "version": SETTINGS_VERSION,
            "app": asdict(
                self._default_preferences()
            ),
            "ui": {},
        }

    def _load_document(self) -> dict[str, Any]:
        if not self.settings_path.exists():
            return self._default_document()

        try:
            raw = json.loads(
                self.settings_path.read_text(
                    encoding="utf-8"
                )
            )
        except (
            OSError,
            json.JSONDecodeError,
        ):
            return self._default_document()

        if not isinstance(raw, dict):
            return self._default_document()

        document = self._default_document()

        if isinstance(
            raw.get("app"),
            dict,
        ):
            document["app"].update(
                raw["app"]
            )

        if isinstance(
            raw.get("ui"),
            dict,
        ):
            document["ui"].update(
                raw["ui"]
            )

        return document

    def _save_document(
        self,
        document: dict[str, Any],
    ) -> None:
        document["version"] = (
            SETTINGS_VERSION
        )

        tmp_path = self.settings_path.with_suffix(
            ".json.tmp"
        )

        tmp_path.write_text(
            json.dumps(
                document,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
        )

        tmp_path.replace(
            self.settings_path
        )

    def load_preferences(self) -> AppPreferences:
        document = self._load_document()
        raw = document.get(
            "app",
            {},
        )

        defaults = self._default_preferences()

        return AppPreferences(
            ai_provider=str(
                raw.get(
                    "ai_provider",
                    defaults.ai_provider,
                )
            ).strip()
            or defaults.ai_provider,
            ollama_base_url=str(
                raw.get(
                    "ollama_base_url",
                    defaults.ollama_base_url,
                )
            ).strip().rstrip("/")
            or defaults.ollama_base_url,
            ollama_model=str(
                raw.get(
                    "ollama_model",
                    defaults.ollama_model,
                )
            ).strip()
            or defaults.ollama_model,
            embedded_runtime_path=str(
                raw.get(
                    "embedded_runtime_path",
                    defaults.embedded_runtime_path,
                )
            ).strip(),
            embedded_model_path=str(
                raw.get(
                    "embedded_model_path",
                    defaults.embedded_model_path,
                )
            ).strip(),
            embedded_ctx_size=max(
                1024,
                int(
                    raw.get(
                        "embedded_ctx_size",
                        defaults.embedded_ctx_size,
                    )
                ),
            ),
            embedded_threads=max(
                0,
                int(
                    raw.get(
                        "embedded_threads",
                        defaults.embedded_threads,
                    )
                ),
            ),
            embedded_gpu_layers=str(
                raw.get(
                    "embedded_gpu_layers",
                    defaults.embedded_gpu_layers,
                )
            ).strip()
            or "auto",
            remember_filters=bool(
                raw.get(
                    "remember_filters",
                    defaults.remember_filters,
                )
            ),
        )

    def save_preferences(
        self,
        preferences: AppPreferences,
    ) -> None:
        document = self._load_document()
        document["app"] = asdict(
            preferences
        )
        self._save_document(
            document
        )

    def load_ui_state(self) -> dict[str, Any]:
        document = self._load_document()
        ui = document.get(
            "ui",
            {},
        )

        return (
            dict(ui)
            if isinstance(ui, dict)
            else {}
        )

    def save_ui_state(
        self,
        state: dict[str, Any],
    ) -> None:
        document = self._load_document()
        document["ui"] = dict(
            state
        )
        self._save_document(
            document
        )

    @staticmethod
    def _keyring_module():
        try:
            import keyring
        except ImportError as exc:
            raise RuntimeError(
                "Falta la dependencia 'keyring'. "
                "Ejecuta: pip install -r requirements-v0.11.txt"
            ) from exc

        return keyring

    def load_youtube_api_key(self) -> str:
        # Windows: use Credential Manager through the native WinAPI first.
        # This avoids relying on dynamic keyring backend discovery inside
        # PyInstaller builds. keyring remains as a compatibility fallback.
        if os.name == "nt":
            try:
                from app.security.windows_credentials import (
                    read_youtube_api_key,
                )

                value = read_youtube_api_key()

                if value:
                    return value.strip()

            except Exception:
                pass

        try:
            keyring = self._keyring_module()
            value = keyring.get_password(
                KEYRING_SERVICE,
                KEYRING_YOUTUBE_USER,
            )
        except Exception:
            return ""

        return (
            value.strip()
            if value
            else ""
        )

    def save_youtube_api_key(
        self,
        api_key: str,
    ) -> None:
        api_key = api_key.strip()

        if os.name == "nt":
            try:
                from app.security.windows_credentials import (
                    delete_youtube_api_key,
                    write_youtube_api_key,
                )

                if api_key:
                    write_youtube_api_key(
                        api_key
                    )
                else:
                    delete_youtube_api_key()

                # Remove any credential left by the old keyring backend.
                # Otherwise clearing the native credential could make the
                # legacy value appear again on the next launch.
                try:
                    keyring = self._keyring_module()
                    keyring.delete_password(
                        KEYRING_SERVICE,
                        KEYRING_YOUTUBE_USER,
                    )
                except Exception:
                    pass

                return

            except Exception as native_exc:
                # Compatibility fallback for unusual Windows policies or
                # systems where the native Credential Manager call fails.
                try:
                    keyring = self._keyring_module()

                    if api_key:
                        keyring.set_password(
                            KEYRING_SERVICE,
                            KEYRING_YOUTUBE_USER,
                            api_key,
                        )
                    else:
                        try:
                            keyring.delete_password(
                                KEYRING_SERVICE,
                                KEYRING_YOUTUBE_USER,
                            )
                        except Exception:
                            pass

                    return

                except Exception:
                    raise RuntimeError(
                        "No pude guardar la API key en Windows "
                        "Credential Manager."
                    ) from native_exc

        keyring = self._keyring_module()

        if api_key:
            try:
                keyring.set_password(
                    KEYRING_SERVICE,
                    KEYRING_YOUTUBE_USER,
                    api_key,
                )
            except Exception as exc:
                raise RuntimeError(
                    "No pude guardar la API key en el almacén "
                    "de credenciales del sistema."
                ) from exc
            return

        try:
            keyring.delete_password(
                KEYRING_SERVICE,
                KEYRING_YOUTUBE_USER,
            )
        except Exception:
            pass

    def youtube_api_key_source(self) -> str:
        if self.load_youtube_api_key():
            return "credential_store"

        if (
            not is_frozen()
            and os.getenv(
                "YOUTUBE_API_KEY",
                "",
            ).strip()
        ):
            return "env"

        return "missing"


@dataclass(frozen=True)
class Settings:
    youtube_api_key: str
    ollama_base_url: str
    ollama_model: str
    db_path: Path
    ai_provider: str = "ollama"

    embedded_runtime_path: str = ""
    embedded_model_path: str = ""
    embedded_ctx_size: int = 4096
    embedded_threads: int = 0
    embedded_gpu_layers: str = "auto"

    @classmethod
    def load(cls) -> "Settings":
        store = SettingsStore()
        preferences = (
            store.load_preferences()
        )

        secure_key = (
            store.load_youtube_api_key()
        )

        env_key = (
            os.getenv(
                "YOUTUBE_API_KEY",
                "",
            ).strip()
            if not is_frozen()
            else ""
        )

        return cls(
            youtube_api_key=(
                secure_key
                or env_key
            ),
            ollama_base_url=(
                preferences.ollama_base_url
                or os.getenv(
                    "OLLAMA_BASE_URL",
                    "http://localhost:11434",
                ).rstrip("/")
            ),
            ollama_model=(
                preferences.ollama_model
                or os.getenv(
                    "OLLAMA_MODEL",
                    "gemma3:4b",
                ).strip()
            ),
            db_path=Path(
                os.getenv(
                    "VIRAL_RADAR_DB",
                    str(
                        database_path()
                    ),
                )
            ),
            ai_provider=(
                preferences.ai_provider
                or "ollama"
            ),
            embedded_runtime_path=(
                preferences.embedded_runtime_path
            ),
            embedded_model_path=(
                preferences.embedded_model_path
            ),
            embedded_ctx_size=(
                preferences.embedded_ctx_size
            ),
            embedded_threads=(
                preferences.embedded_threads
            ),
            embedded_gpu_layers=(
                preferences.embedded_gpu_layers
            ),
        )

    @classmethod
    def from_env(cls) -> "Settings":
        # Compatibilidad con todo el código anterior.
        return cls.load()
