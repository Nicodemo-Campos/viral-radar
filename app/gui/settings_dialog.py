from __future__ import annotations

import traceback
from pathlib import Path

import httpx
from PySide6.QtCore import Qt, QThread, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from app.ai.hardware import detect_hardware
from app.ai.llama_runtime import (
    EmbeddedRuntimeConfig,
    get_global_manager,
    resolve_gguf_model,
    resolve_llama_server,
    stop_global_runtime,
)
from app.config import AppPreferences, Settings, SettingsStore
from app.gui.worker import AsyncWorker
from app.gui.model_download_dialog import ModelDownloadDialog
from app.ai.model_manager import managed_model_path, model_is_installed


async def test_youtube_api_key(api_key: str) -> dict:
    api_key = api_key.strip()
    if not api_key:
        return {"ok": False, "message": "La API key está vacía."}

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            response = await client.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={
                    "part": "id",
                    "id": "dQw4w9WgXcQ",
                    "key": api_key,
                },
            )
    except httpx.RequestError as exc:
        return {
            "ok": False,
            "message": f"No pude conectar con YouTube: {exc}",
        }

    if response.is_success:
        return {
            "ok": True,
            "message": (
                "YouTube Data API respondió correctamente. "
                "La prueba usa videos.list, no search.list."
            ),
        }

    try:
        payload = response.json()
        detail = payload.get("error", {}).get("message", "")
    except Exception:
        detail = response.text[:300]

    return {
        "ok": False,
        "message": (
            f"YouTube respondió HTTP {response.status_code}. "
            f"{detail or 'Revisa la API key.'}"
        ),
    }


async def test_ollama_connection(base_url: str, model: str) -> dict:
    base_url = base_url.strip().rstrip("/")
    model = model.strip()

    if not base_url:
        return {"ok": False, "message": "La URL de Ollama está vacía."}

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(f"{base_url}/api/tags")
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:
        return {
            "ok": False,
            "message": f"No pude conectar con Ollama: {exc}",
        }

    names = {
        str(item.get("name", ""))
        for item in payload.get("models", [])
    }

    if model and model not in names:
        preview = ", ".join(sorted(names)[:6]) or "ninguno"
        return {
            "ok": False,
            "message": (
                f"Ollama está conectado, pero '{model}' no aparece instalado. "
                f"Detectados: {preview}"
            ),
        }

    return {
        "ok": True,
        "message": "Ollama conectado" + (f" · {model}" if model else ""),
    }


def test_embedded_connection(
    runtime_path: str,
    model_path: str,
    ctx_size: int,
    threads: int,
    gpu_layers: str,
) -> dict:
    server = resolve_llama_server(runtime_path)
    model = resolve_gguf_model(model_path)

    if server is None:
        return {
            "ok": False,
            "message": (
                "No encontré llama-server. Selecciona el ejecutable."
            ),
        }

    if model is None:
        return {
            "ok": False,
            "message": "No encontré un archivo GGUF válido.",
        }

    config = EmbeddedRuntimeConfig(
        server_path=server,
        model_path=model,
        ctx_size=max(1024, ctx_size),
        threads=max(0, threads),
        gpu_layers=gpu_layers.strip() or "auto",
    )

    manager = get_global_manager(config)

    try:
        base_url = manager.ensure_started()
    except Exception as exc:
        return {"ok": False, "message": str(exc)}

    return {
        "ok": True,
        "message": f"IA integrada lista · {model.name} · {base_url}",
    }


class SettingsDialog(QDialog):
    def __init__(self, *, store: SettingsStore, parent=None):
        super().__init__(parent)

        self.store = store
        self.preferences = store.load_preferences()
        self._thread: QThread | None = None
        self._worker: AsyncWorker | None = None
        self._check_target: QLabel | None = None

        self.setWindowTitle("Configuración · Viral Radar")
        self.resize(780, 760)

        self._build_ui()
        self._load_values()
        self._update_provider_ui()

    def _section_title(self, text: str) -> QLabel:
        label = QLabel(text)
        font = label.font()
        font.setBold(True)
        font.setPointSize(font.pointSize() + 1)
        label.setFont(font)
        return label

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        root.addWidget(self._section_title("YouTube Data API"))
        youtube_frame = QFrame()
        youtube_frame.setFrameShape(QFrame.Shape.StyledPanel)
        youtube_form = QFormLayout(youtube_frame)

        api_row = QHBoxLayout()
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.show_api_checkbox = QCheckBox("Mostrar")
        self.show_api_checkbox.toggled.connect(self._toggle_api_visibility)
        api_row.addWidget(self.api_key_edit, 1)
        api_row.addWidget(self.show_api_checkbox)
        youtube_form.addRow("API Key:", api_row)

        self.youtube_test_button = QPushButton("Probar conexión")
        self.youtube_test_button.clicked.connect(self._test_youtube)
        self.youtube_status = QLabel("Sin probar.")
        self.youtube_status.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.youtube_test_button)
        row.addWidget(self.youtube_status, 1)
        youtube_form.addRow("Estado:", row)

        note = QLabel(
            "En Windows, la API key se guarda en Windows Credential Manager; "
            "no se escribe en settings.json ni en la base de datos."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #777;")
        youtube_form.addRow("", note)
        root.addWidget(youtube_frame)

        root.addWidget(self._section_title("Motor de IA"))

        provider_frame = QFrame()
        provider_frame.setFrameShape(QFrame.Shape.StyledPanel)
        provider_form = QFormLayout(provider_frame)

        self.ai_provider_combo = QComboBox()
        self.ai_provider_combo.addItem("Ollama externo", "ollama")
        self.ai_provider_combo.addItem("IA integrada (GGUF)", "embedded")
        self.ai_provider_combo.currentIndexChanged.connect(
            self._update_provider_ui
        )
        provider_form.addRow("Motor:", self.ai_provider_combo)

        self.hardware_label = QLabel(detect_hardware().summary)
        self.hardware_label.setWordWrap(True)
        self.hardware_label.setStyleSheet("color: #777;")
        provider_form.addRow("Hardware:", self.hardware_label)
        root.addWidget(provider_frame)

        self.ollama_frame = QFrame()
        self.ollama_frame.setFrameShape(QFrame.Shape.StyledPanel)
        ollama_form = QFormLayout(self.ollama_frame)

        self.ollama_url_edit = QLineEdit()
        self.ollama_model_edit = QLineEdit()
        ollama_form.addRow("URL Ollama:", self.ollama_url_edit)
        ollama_form.addRow("Modelo:", self.ollama_model_edit)

        self.ollama_test_button = QPushButton("Probar Ollama")
        self.ollama_test_button.clicked.connect(self._test_ollama)
        self.ollama_status = QLabel("Sin probar.")
        self.ollama_status.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.ollama_test_button)
        row.addWidget(self.ollama_status, 1)
        ollama_form.addRow("Estado:", row)
        root.addWidget(self.ollama_frame)

        self.embedded_frame = QFrame()
        self.embedded_frame.setFrameShape(QFrame.Shape.StyledPanel)
        embedded_form = QFormLayout(self.embedded_frame)

        self.runtime_edit = QLineEdit()
        runtime_browse = QPushButton("Buscar...")
        runtime_browse.clicked.connect(self._browse_runtime)
        runtime_row = QHBoxLayout()
        runtime_row.addWidget(self.runtime_edit, 1)
        runtime_row.addWidget(runtime_browse)
        embedded_form.addRow("llama-server:", runtime_row)

        self.model_edit = QLineEdit()
        model_browse = QPushButton("Buscar...")
        model_browse.clicked.connect(self._browse_model)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model_edit, 1)
        model_row.addWidget(model_browse)
        embedded_form.addRow("Modelo GGUF:", model_row)

        self.download_model_button = QPushButton(
            "Descargar Qwen3 1.7B recomendado"
        )
        self.download_model_button.clicked.connect(
            self._download_recommended_model
        )

        self.model_manager_status = QLabel("")
        self.model_manager_status.setWordWrap(True)
        self.model_manager_status.setStyleSheet(
            "color: #777;"
        )

        model_manager_row = QHBoxLayout()
        model_manager_row.addWidget(
            self.download_model_button
        )
        model_manager_row.addWidget(
            self.model_manager_status,
            1,
        )

        embedded_form.addRow(
            "Modelo oficial:",
            model_manager_row,
        )

        self.ctx_spin = QSpinBox()
        self.ctx_spin.setRange(1024, 131072)
        self.ctx_spin.setSingleStep(1024)
        embedded_form.addRow("Contexto:", self.ctx_spin)

        self.threads_spin = QSpinBox()
        self.threads_spin.setRange(0, 256)
        self.threads_spin.setSpecialValueText("Auto")
        embedded_form.addRow("Hilos CPU:", self.threads_spin)

        self.gpu_layers_edit = QLineEdit()
        self.gpu_layers_edit.setPlaceholderText("auto / all / 0 / número")
        embedded_form.addRow("GPU layers:", self.gpu_layers_edit)

        self.embedded_test_button = QPushButton("Cargar y probar GGUF")
        self.embedded_test_button.clicked.connect(self._test_embedded)
        self.embedded_status = QLabel("Sin probar.")
        self.embedded_status.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.embedded_test_button)
        row.addWidget(self.embedded_status, 1)
        embedded_form.addRow("Estado:", row)

        note = QLabel(
            "Viral Radar ejecuta llama-server como proceso privado. "
            "El instalador puede incluir el runtime, pero el modelo GGUF "
            "se descarga por separado cuando lo quieras usar. "
            "También se autodetectan ./runtime y modelos administrados."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #777;")
        embedded_form.addRow("", note)
        root.addWidget(self.embedded_frame)

        root.addWidget(self._section_title("Aplicación"))
        app_frame = QFrame()
        app_frame.setFrameShape(QFrame.Shape.StyledPanel)
        app_form = QFormLayout(app_frame)

        self.remember_filters_checkbox = QCheckBox(
            "Recordar filtros entre sesiones"
        )
        app_form.addRow("Preferencias:", self.remember_filters_checkbox)

        config_path = QLabel(str(self.store.settings_path))
        config_path.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        config_path.setWordWrap(True)
        config_path.setStyleSheet("color: #777;")
        app_form.addRow("Archivo:", config_path)
        root.addWidget(app_frame)

        root.addStretch(1)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

    def _load_values(self) -> None:
        current = Settings.load()
        self.api_key_edit.setText(current.youtube_api_key)

        index = self.ai_provider_combo.findData(self.preferences.ai_provider)
        if index >= 0:
            self.ai_provider_combo.setCurrentIndex(index)

        self.ollama_url_edit.setText(self.preferences.ollama_base_url)
        self.ollama_model_edit.setText(self.preferences.ollama_model)

        detected_runtime = resolve_llama_server(
            self.preferences.embedded_runtime_path
        )
        detected_model = resolve_gguf_model(
            self.preferences.embedded_model_path
        )

        self.runtime_edit.setText(
            self.preferences.embedded_runtime_path
            or (str(detected_runtime) if detected_runtime else "")
        )
        self.model_edit.setText(
            self.preferences.embedded_model_path
            or (str(detected_model) if detected_model else "")
        )
        self.ctx_spin.setValue(self.preferences.embedded_ctx_size)
        self.threads_spin.setValue(self.preferences.embedded_threads)
        self.gpu_layers_edit.setText(self.preferences.embedded_gpu_layers)
        self.remember_filters_checkbox.setChecked(
            self.preferences.remember_filters
        )

        self._update_model_manager_status()

    def _update_provider_ui(self, *args) -> None:
        del args
        provider = self.ai_provider_combo.currentData() or "ollama"
        self.ollama_frame.setVisible(provider == "ollama")
        self.embedded_frame.setVisible(provider == "embedded")

    def _toggle_api_visibility(self, visible: bool) -> None:
        self.api_key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal
            if visible
            else QLineEdit.EchoMode.Password
        )

    def _update_model_manager_status(self) -> None:
        if model_is_installed():
            path = managed_model_path()
            size_gb = (
                path.stat().st_size
                / 1024**3
            )
            self.model_manager_status.setText(
                f"✓ Instalado · {size_gb:.2f} GB"
            )
            self.download_model_button.setText(
                "Verificar / volver a descargar"
            )
        else:
            self.model_manager_status.setText(
                "No instalado · descarga opcional (~1.3 GB)"
            )
            self.download_model_button.setText(
                "Descargar Qwen3 1.7B recomendado"
            )

    def _download_recommended_model(self) -> None:
        if self._thread_running():
            return

        dialog = ModelDownloadDialog(
            parent=self
        )

        result = dialog.exec()

        if (
            result
            == QDialog.DialogCode.Accepted
            and dialog.result_path
        ):
            self.model_edit.setText(
                str(
                    dialog.result_path
                )
            )
            self._update_model_manager_status()

    def _browse_runtime(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar llama-server",
            self.runtime_edit.text() or str(Path.cwd()),
            "llama-server (llama-server.exe llama-server);;Todos los archivos (*)",
        )
        if path:
            self.runtime_edit.setText(path)

    def _browse_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar modelo GGUF",
            self.model_edit.text() or str(Path.cwd()),
            "Modelos GGUF (*.gguf);;Todos los archivos (*)",
        )
        if path:
            self.model_edit.setText(path)

    def _thread_running(self) -> bool:
        if self._thread is None:
            return False
        try:
            return self._thread.isRunning()
        except RuntimeError:
            self._thread = None
            self._worker = None
            return False

    def _set_check_busy(self, busy: bool) -> None:
        for button in (
            self.youtube_test_button,
            self.ollama_test_button,
            self.embedded_test_button,
            self.download_model_button,
        ):
            button.setDisabled(busy)

        save = self.buttons.button(
            QDialogButtonBox.StandardButton.Save
        )
        if save is not None:
            save.setDisabled(busy)

    def _run_check(self, fn, *args, target: QLabel) -> None:
        if self._thread_running():
            return

        self._check_target = target
        target.setText("Probando...")
        self._set_check_busy(True)

        thread = QThread(self)
        worker = AsyncWorker(fn, *args)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.finished.connect(
            self._on_check_success,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.failed.connect(
            self._on_check_failure,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.done.connect(thread.quit)
        worker.done.connect(worker.deleteLater)
        thread.finished.connect(
            self._on_check_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        thread.finished.connect(thread.deleteLater)

        self._thread = thread
        self._worker = worker
        thread.start()

    @Slot(object)
    def _on_check_success(self, result) -> None:
        if self._check_target is None:
            return
        ok = bool(result.get("ok"))
        message = str(result.get("message", "Sin detalles."))
        self._check_target.setText(("✓ " if ok else "⚠ ") + message)
        self._check_target.setStyleSheet(
            "color: #2e8b57;" if ok else "color: #b8860b;"
        )

    @Slot(str)
    def _on_check_failure(self, traceback_text: str) -> None:
        if self._check_target is None:
            return
        last = (
            traceback_text.strip().splitlines()[-1]
            if traceback_text.strip()
            else "Error desconocido"
        )
        self._check_target.setText("✗ " + last)
        self._check_target.setStyleSheet("color: #b22222;")

    @Slot()
    def _on_check_finished(self) -> None:
        self._thread = None
        self._worker = None
        self._check_target = None
        self._set_check_busy(False)

    def _test_youtube(self) -> None:
        self._run_check(
            test_youtube_api_key,
            self.api_key_edit.text(),
            target=self.youtube_status,
        )

    def _test_ollama(self) -> None:
        self._run_check(
            test_ollama_connection,
            self.ollama_url_edit.text(),
            self.ollama_model_edit.text(),
            target=self.ollama_status,
        )

    def _test_embedded(self) -> None:
        self._run_check(
            test_embedded_connection,
            self.runtime_edit.text(),
            self.model_edit.text(),
            self.ctx_spin.value(),
            self.threads_spin.value(),
            self.gpu_layers_edit.text(),
            target=self.embedded_status,
        )

    def _save(self) -> None:
        if self._thread_running():
            return

        provider = self.ai_provider_combo.currentData() or "ollama"
        ollama_url = self.ollama_url_edit.text().strip().rstrip("/")
        ollama_model = self.ollama_model_edit.text().strip()

        if provider == "ollama" and (not ollama_url or not ollama_model):
            QMessageBox.warning(
                self,
                "Configuración incompleta",
                "URL de Ollama y modelo son obligatorios.",
            )
            return

        runtime_path = self.runtime_edit.text().strip()
        model_path = self.model_edit.text().strip()

        if provider == "embedded":
            server = resolve_llama_server(runtime_path)
            model = resolve_gguf_model(model_path)
            if server is None or model is None:
                QMessageBox.warning(
                    self,
                    "IA integrada incompleta",
                    (
                        "Selecciona un llama-server válido y un archivo .gguf "
                        "antes de guardar IA integrada."
                    ),
                )
                return
            runtime_path = str(server)
            model_path = str(model)

        try:
            self.store.save_youtube_api_key(self.api_key_edit.text())

            preferences = AppPreferences(
                ai_provider=provider,
                ollama_base_url=ollama_url or "http://localhost:11434",
                ollama_model=ollama_model or "gemma3:4b",
                embedded_runtime_path=runtime_path,
                embedded_model_path=model_path,
                embedded_ctx_size=self.ctx_spin.value(),
                embedded_threads=self.threads_spin.value(),
                embedded_gpu_layers=(
                    self.gpu_layers_edit.text().strip() or "auto"
                ),
                remember_filters=self.remember_filters_checkbox.isChecked(),
            )
            self.store.save_preferences(preferences)

            if provider != "embedded":
                stop_global_runtime()

            self.preferences = preferences

        except Exception as exc:
            message = QMessageBox(self)
            message.setIcon(QMessageBox.Icon.Critical)
            message.setWindowTitle("No pude guardar")
            message.setText(str(exc))
            message.setDetailedText(traceback.format_exc())
            message.exec()
            return

        self.accept()

    def closeEvent(self, event) -> None:
        if self._thread_running():
            QMessageBox.information(
                self,
                "Configuración",
                "Espera a que termine la prueba de conexión.",
            )
            event.ignore()
            return
        event.accept()
