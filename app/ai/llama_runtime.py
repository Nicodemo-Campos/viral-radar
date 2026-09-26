from __future__ import annotations

import atexit
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from app.config import Settings, SettingsStore
from app.paths import managed_runtime_dir, models_dir
from app.errors import AIUnavailableError


logger = logging.getLogger(__name__)


def application_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def _runtime_binary_name() -> str:
    return "llama-server.exe" if os.name == "nt" else "llama-server"


def resolve_llama_server(configured: str = "") -> Path | None:
    candidates: list[Path] = []

    root = application_root()
    store = SettingsStore()

    # Primero el runtime administrado por el instalador.
    candidates.extend(
        [
            managed_runtime_dir()
            / _runtime_binary_name(),
        ]
    )

    if configured.strip():
        configured_path = (
            Path(configured)
            .expanduser()
        )

        if configured_path not in candidates:
            candidates.append(
                configured_path
            )

    candidates.extend(
        [
            store.config_dir
            / "runtime"
            / _runtime_binary_name(),
            root
            / "runtime"
            / _runtime_binary_name(),
        ]
    )

    on_path = shutil.which("llama-server")
    if on_path:
        candidates.append(Path(on_path))

    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        if resolved.exists() and resolved.is_file():
            return resolved
    return None


def resolve_gguf_model(
    configured: str = "",
) -> Path | None:
    candidates: list[
        Path
    ] = []

    # Modelo administrado por Viral Radar en LocalAppData.
    managed = models_dir()

    candidates.append(
        managed
        / "Qwen3-1.7B-Q4_K_M.gguf"
    )
    candidates.append(
        managed
        / "viral-radar-model.gguf"
    )

    if managed.exists():
        candidates.extend(
            sorted(
                managed.glob(
                    "*.gguf"
                )
            )
        )

    # Luego un modelo personalizado elegido por el usuario.
    if configured.strip():
        candidates.append(
            Path(
                configured
            ).expanduser()
        )

    # Compatibilidad con desarrollo.
    root = application_root()

    for directory in (
        root / "models",
        SettingsStore()
        .config_dir
        / "models",
    ):
        candidates.append(
            directory
            / "viral-radar-model.gguf"
        )

        if directory.exists():
            candidates.extend(
                sorted(
                    directory.glob(
                        "*.gguf"
                    )
                )
            )

    seen: set[str] = set()

    for candidate in candidates:
        try:
            resolved = (
                candidate.resolve()
            )
        except OSError:
            resolved = candidate

        key = str(
            resolved
        ).lower()

        if key in seen:
            continue

        seen.add(
            key
        )

        if (
            resolved.exists()
            and resolved.is_file()
            and resolved.suffix.lower()
            == ".gguf"
        ):
            return resolved

    return None


@dataclass(frozen=True)
class EmbeddedRuntimeConfig:
    server_path: Path
    model_path: Path
    ctx_size: int = 4096
    threads: int = 0
    gpu_layers: str = "auto"
    startup_timeout: float = 150.0

    @classmethod
    def from_settings(cls, settings: Settings) -> "EmbeddedRuntimeConfig":
        server = resolve_llama_server(settings.embedded_runtime_path)
        model = resolve_gguf_model(settings.embedded_model_path)
        if server is None:
            raise AIUnavailableError(
                "No encontré llama-server. "
                "Selecciona el ejecutable en ⚙ Configuración."
            )
        if model is None:
            raise AIUnavailableError(
                "No encontré un modelo GGUF. "
                "Selecciona el archivo .gguf en ⚙ Configuración."
            )
        return cls(
            server_path=server,
            model_path=model,
            ctx_size=max(1024, settings.embedded_ctx_size),
            threads=max(0, settings.embedded_threads),
            gpu_layers=settings.embedded_gpu_layers.strip() or "auto",
        )

    @property
    def signature(self) -> tuple:
        try:
            stat = self.model_path.stat()
            model_identity = (
                str(self.model_path.resolve()),
                stat.st_size,
                stat.st_mtime_ns,
            )
        except OSError:
            model_identity = (str(self.model_path), 0, 0)
        return (
            str(self.server_path),
            model_identity,
            self.ctx_size,
            self.threads,
            self.gpu_layers,
        )


def embedded_model_identity(model_path: Path) -> str:
    try:
        stat = model_path.stat()
        return f"{model_path.name}:{stat.st_size}:{stat.st_mtime_ns}"
    except OSError:
        return str(model_path)


class LlamaServerManager:
    def __init__(self, config: EmbeddedRuntimeConfig):
        self.config = config
        self.process: subprocess.Popen | None = None
        self.port: int | None = None
        self._log_handle = None
        self._lock = threading.RLock()

    @property
    def base_url(self) -> str:
        if self.port is None:
            raise AIUnavailableError("llama-server todavía no tiene puerto.")
        return f"http://127.0.0.1:{self.port}"

    def _find_free_port(self) -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])

    def _log_path(self) -> Path:
        directory = SettingsStore().config_dir / "logs"
        directory.mkdir(parents=True, exist_ok=True)
        return directory / "llama-server.log"

    def is_running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def _health_ok(self) -> bool:
        if not self.is_running() or self.port is None:
            return False
        try:
            response = httpx.get(self.base_url + "/health", timeout=2.0)
        except httpx.RequestError:
            return False
        return response.status_code == 200

    def ensure_started(self) -> str:
        with self._lock:
            if self._health_ok():
                return self.base_url

            if self.is_running():
                self.stop()

            self.port = self._find_free_port()
            args = [
                str(self.config.server_path),
                "--model",
                str(self.config.model_path),
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--ctx-size",
                str(self.config.ctx_size),
                "--parallel",
                "1",
                "--n-predict",
                "2048",
                "--reasoning-budget",
                "0",
                "--n-gpu-layers",
                str(self.config.gpu_layers),
                "--fit",
                "on",
            ]
            if self.config.threads > 0:
                args.extend(["--threads", str(self.config.threads)])

            log_path = self._log_path()
            self._log_handle = open(
                log_path,
                "a",
                encoding="utf-8",
                buffering=1,
            )
            self._log_handle.write(
                "\n\n=== Viral Radar llama-server start ===\n"
            )
            self._log_handle.write(f"Model: {self.config.model_path}\n")

            creationflags = 0
            if os.name == "nt":
                creationflags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)

            try:
                self.process = subprocess.Popen(
                    args,
                    stdin=subprocess.DEVNULL,
                    stdout=self._log_handle,
                    stderr=self._log_handle,
                    creationflags=creationflags,
                    cwd=str(self.config.server_path.parent),
                )
            except OSError as exc:
                self._close_log()
                raise AIUnavailableError(
                    "No pude iniciar llama-server. "
                    f"Ejecutable: {self.config.server_path}"
                ) from exc

            logger.info(
                "Embedded llama-server started pid=%s port=%s model=%s",
                self.process.pid,
                self.port,
                self.config.model_path,
            )

            deadline = time.monotonic() + self.config.startup_timeout
            last_status = ""

            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    code = self.process.returncode
                    self.stop()
                    raise AIUnavailableError(
                        "llama-server se cerró durante el arranque "
                        f"(código {code}). Revisa llama-server.log."
                    )

                try:
                    response = httpx.get(
                        self.base_url + "/health",
                        timeout=2.0,
                    )
                    if response.status_code == 200:
                        logger.info(
                            "Embedded llama-server ready port=%s",
                            self.port,
                        )
                        return self.base_url
                    last_status = f"HTTP {response.status_code}"
                except httpx.RequestError as exc:
                    last_status = str(exc)

                time.sleep(0.35)

            self.stop()
            raise AIUnavailableError(
                "llama-server tardó demasiado en cargar el modelo. "
                f"Último estado: {last_status or 'sin respuesta'}"
            )

    def stop(self) -> None:
        with self._lock:
            process = self.process
            self.process = None
            self.port = None

            if process is not None:
                try:
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=8)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=5)
                except Exception:
                    logger.exception("Failed stopping embedded llama-server")

            self._close_log()

    def _close_log(self) -> None:
        if self._log_handle is not None:
            try:
                self._log_handle.flush()
                self._log_handle.close()
            except Exception:
                pass
            self._log_handle = None


_GLOBAL_LOCK = threading.RLock()
_GLOBAL_MANAGER: LlamaServerManager | None = None


def get_global_manager(config: EmbeddedRuntimeConfig) -> LlamaServerManager:
    global _GLOBAL_MANAGER
    with _GLOBAL_LOCK:
        if (
            _GLOBAL_MANAGER is None
            or _GLOBAL_MANAGER.config.signature != config.signature
        ):
            if _GLOBAL_MANAGER is not None:
                _GLOBAL_MANAGER.stop()
            _GLOBAL_MANAGER = LlamaServerManager(config)
        return _GLOBAL_MANAGER


def stop_global_runtime() -> None:
    global _GLOBAL_MANAGER
    with _GLOBAL_LOCK:
        if _GLOBAL_MANAGER is not None:
            _GLOBAL_MANAGER.stop()
            _GLOBAL_MANAGER = None


def global_runtime_status() -> dict:
    with _GLOBAL_LOCK:
        manager = _GLOBAL_MANAGER
        if manager is None:
            return {"running": False, "base_url": None}
        return {
            "running": manager.is_running(),
            "base_url": (
                manager.base_url
                if manager.port is not None
                else None
            ),
            "model": str(manager.config.model_path),
        }


atexit.register(stop_global_runtime)
