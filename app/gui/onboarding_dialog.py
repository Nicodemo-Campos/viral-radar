from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Slot
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.ai.llama_runtime import (
    resolve_gguf_model,
    resolve_llama_server,
)
from app.ai.model_manager import (
    QWEN_MODEL_LABEL,
    managed_model_path,
    model_is_installed,
)
from app.config import AppPreferences, SettingsStore
from app.gui.model_download_dialog import ModelDownloadDialog
from app.gui.settings_dialog import (
    test_ollama_connection,
    test_youtube_api_key,
)
from app.gui.worker import AsyncWorker
from app.paths import user_root
from app.profiles.loader import list_profiles


class OnboardingDialog(QDialog):
    """
    First-run assistant.

    Step 1 validates and stores the YouTube API key.
    Step 2 configures integrated AI, Ollama, or explicitly defers AI setup.
    Step 3 summarizes the configuration before entering the app.
    """

    def __init__(
        self,
        *,
        store: SettingsStore | None = None,
        initial_profile: str | None = None,
        parent=None,
    ):
        super().__init__(parent)

        self.store = store or SettingsStore()
        self.preferences = self.store.load_preferences()
        self.initial_profile = (
            initial_profile.strip()
            if initial_profile
            else ""
        )

        self._thread: QThread | None = None
        self._worker: AsyncWorker | None = None
        self._check_kind: str | None = None
        self._check_value = None

        self._youtube_verified_key = ""
        self._ollama_verified: tuple[str, str] | None = None
        self._ai_choice = "embedded"

        self.setWindowTitle("Primer inicio · Viral Radar")
        self.resize(720, 520)
        self.setMinimumSize(680, 480)

        self._build_ui()
        self._load_initial_values()

        state = self.store.load_ui_state()
        start_page = int(
            state.get(
                "onboarding_v016_step",
                0,
            )
            or 0
        )

        if not self._youtube_verified_key:
            start_page = 0

        self._show_page(
            max(
                0,
                min(
                    2,
                    start_page,
                ),
            )
        )

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _title(self, text: str) -> QLabel:
        label = QLabel(text)
        font = label.font()
        font.setBold(True)
        font.setPointSize(font.pointSize() + 4)
        label.setFont(font)
        return label

    def _muted(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("color: #777;")
        return label

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 22)
        root.setSpacing(14)

        self.step_label = QLabel("")
        self.step_label.setStyleSheet("color: #777;")
        root.addWidget(self.step_label)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_youtube_page())
        self.stack.addWidget(self._build_ai_page())
        self.stack.addWidget(self._build_ready_page())
        root.addWidget(self.stack, 1)

        nav = QHBoxLayout()

        self.cancel_button = QPushButton("Salir por ahora")
        self.cancel_button.clicked.connect(self.reject)

        self.back_button = QPushButton("Atrás")
        self.back_button.clicked.connect(self._back)

        self.next_button = QPushButton("Continuar")
        self.next_button.setMinimumHeight(38)
        self.next_button.clicked.connect(self._next)

        nav.addWidget(self.cancel_button)
        nav.addStretch(1)
        nav.addWidget(self.back_button)
        nav.addWidget(self.next_button)

        root.addLayout(nav)

    def _build_youtube_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        layout.addWidget(self._title("Conecta YouTube"))

        intro = QLabel(
            "Viral Radar necesita tu propia YouTube Data API key para descubrir "
            "videos y actualizar métricas. La aplicación nunca incluye una API "
            "key compartida."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        form = QFormLayout(frame)

        api_row = QHBoxLayout()
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("Pega aquí tu YouTube API key")
        self.api_key_edit.textChanged.connect(self._api_changed)

        self.show_api_checkbox = QCheckBox("Mostrar")
        self.show_api_checkbox.toggled.connect(self._toggle_api_visibility)

        api_row.addWidget(self.api_key_edit, 1)
        api_row.addWidget(self.show_api_checkbox)
        form.addRow("API key:", api_row)

        status_row = QHBoxLayout()
        self.youtube_test_button = QPushButton("Probar conexión")
        self.youtube_test_button.clicked.connect(self._test_youtube)
        self.youtube_status = QLabel("Aún no verificada.")
        self.youtube_status.setWordWrap(True)

        status_row.addWidget(self.youtube_test_button)
        status_row.addWidget(self.youtube_status, 1)
        form.addRow("Estado:", status_row)

        layout.addWidget(frame)

        layout.addWidget(
            self._muted(
                "Si la prueba es correcta, la key se guardará en Windows "
                "Credential Manager al continuar. No se escribe en "
                "ViralRadar.exe, settings.json ni viral.db."
            )
        )
        layout.addStretch(1)

        return page

    def _build_ai_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        layout.addWidget(self._title("Elige cómo usar IA"))

        intro = QLabel(
            "La IA es opcional, pero permite medir relevancia semántica del "
            "nicho. La opción integrada no requiere instalar Ollama."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.ai_group = QButtonGroup(self)

        self.embedded_radio = QRadioButton(
            "IA integrada — recomendada"
        )
        self.ollama_radio = QRadioButton(
            "Usar Ollama externo"
        )
        self.later_radio = QRadioButton(
            "Configurar IA más tarde"
        )

        self.ai_group.addButton(self.embedded_radio)
        self.ai_group.addButton(self.ollama_radio)
        self.ai_group.addButton(self.later_radio)

        self.embedded_radio.toggled.connect(self._ai_choice_changed)
        self.ollama_radio.toggled.connect(self._ai_choice_changed)
        self.later_radio.toggled.connect(self._ai_choice_changed)

        layout.addWidget(self.embedded_radio)

        self.embedded_frame = QFrame()
        self.embedded_frame.setFrameShape(QFrame.Shape.StyledPanel)
        embedded_form = QFormLayout(self.embedded_frame)

        self.runtime_status = QLabel("")
        self.runtime_status.setWordWrap(True)
        embedded_form.addRow("Runtime:", self.runtime_status)

        self.model_status = QLabel("")
        self.model_status.setWordWrap(True)

        self.download_model_button = QPushButton(
            "Descargar y configurar Qwen3"
        )
        self.download_model_button.clicked.connect(
            self._download_integrated_model
        )

        model_row = QHBoxLayout()
        model_row.addWidget(self.download_model_button)
        model_row.addWidget(self.model_status, 1)
        embedded_form.addRow(f"{QWEN_MODEL_LABEL}:", model_row)

        layout.addWidget(self.embedded_frame)

        layout.addWidget(self.ollama_radio)

        self.ollama_frame = QFrame()
        self.ollama_frame.setFrameShape(QFrame.Shape.StyledPanel)
        ollama_form = QFormLayout(self.ollama_frame)

        self.ollama_url_edit = QLineEdit()
        self.ollama_model_edit = QLineEdit()
        self.ollama_url_edit.textChanged.connect(
            self._ollama_values_changed
        )
        self.ollama_model_edit.textChanged.connect(
            self._ollama_values_changed
        )

        ollama_form.addRow("URL:", self.ollama_url_edit)
        ollama_form.addRow("Modelo:", self.ollama_model_edit)

        ollama_row = QHBoxLayout()
        self.ollama_test_button = QPushButton("Probar Ollama")
        self.ollama_test_button.clicked.connect(self._test_ollama)
        self.ollama_status = QLabel("Aún no verificado.")
        self.ollama_status.setWordWrap(True)

        ollama_row.addWidget(self.ollama_test_button)
        ollama_row.addWidget(self.ollama_status, 1)
        ollama_form.addRow("Estado:", ollama_row)

        layout.addWidget(self.ollama_frame)
        layout.addWidget(self.later_radio)
        layout.addStretch(1)

        return page

    def _build_ready_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        layout.addWidget(self._title("Todo listo"))

        message = QLabel(
            "Esta es la configuración inicial. Puedes cambiarla más tarde "
            "desde ⚙ Configuración."
        )
        message.setWordWrap(True)
        layout.addWidget(message)

        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        form = QFormLayout(frame)

        self.ready_youtube = QLabel("")
        self.ready_youtube.setWordWrap(True)
        self.ready_ai = QLabel("")
        self.ready_ai.setWordWrap(True)
        self.ready_profile = QLabel("")
        self.ready_profile.setWordWrap(True)
        self.ready_data = QLabel(str(user_root()))
        self.ready_data.setWordWrap(True)
        self.ready_data.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        form.addRow("YouTube:", self.ready_youtube)
        form.addRow("IA:", self.ready_ai)
        form.addRow("Perfil inicial:", self.ready_profile)
        form.addRow("Datos locales:", self.ready_data)

        layout.addWidget(frame)

        tip = self._muted(
            "Viral Radar guarda base de datos, perfiles, modelos, logs y "
            "backups dentro de tu carpeta local de usuario."
        )
        layout.addWidget(tip)
        layout.addStretch(1)

        return page

    def _load_initial_values(self) -> None:
        saved_api_key = (
            self.store.load_youtube_api_key()
        )
        self.api_key_edit.setText(
            saved_api_key
        )

        state = self.store.load_ui_state()
        if (
            saved_api_key
            and state.get(
                "onboarding_v016_youtube_verified"
            )
        ):
            self._youtube_verified_key = (
                saved_api_key
            )
            self.youtube_status.setText(
                "✓ Verificada anteriormente."
            )
            self.youtube_status.setStyleSheet(
                "color: #2e8b57;"
            )

        self.ollama_url_edit.setText(
            self.preferences.ollama_base_url
        )
        self.ollama_model_edit.setText(
            self.preferences.ollama_model
        )

        saved_choice = str(
            state.get(
                "onboarding_v016_ai_choice",
                "",
            )
        )

        if saved_choice == "embedded":
            self.embedded_radio.setChecked(True)
            self._ai_choice = "embedded"
        elif saved_choice == "ollama":
            self.ollama_radio.setChecked(True)
            self._ai_choice = "ollama"

            if int(
                state.get(
                    "onboarding_v016_step",
                    0,
                )
                or 0
            ) >= 2:
                self._ollama_verified = (
                    self.ollama_url_edit.text().strip().rstrip("/"),
                    self.ollama_model_edit.text().strip(),
                )
                self.ollama_status.setText(
                    "✓ Verificado anteriormente."
                )
                self.ollama_status.setStyleSheet(
                    "color: #2e8b57;"
                )
        elif saved_choice == "later":
            self.later_radio.setChecked(True)
            self._ai_choice = "later"
        else:
            # Integrated AI is the recommended path for a new installation,
            # even though the legacy default preference is Ollama.
            self.embedded_radio.setChecked(True)
            self._ai_choice = "embedded"

        self._refresh_integrated_status()
        self._refresh_ai_visibility()

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------
    def _show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.step_label.setText(f"Paso {index + 1} de 3")

        self.back_button.setVisible(index > 0)
        self.cancel_button.setVisible(index < 2)

        if index == 0:
            self.next_button.setText("Guardar y continuar")
            self._refresh_youtube_continue()
        elif index == 1:
            self.next_button.setText("Continuar")
            self._refresh_ai_continue()
        else:
            self.next_button.setText("Empezar a usar Viral Radar")
            self.next_button.setEnabled(True)
            self._refresh_ready_summary()

    def _back(self) -> None:
        if self._thread_running():
            return

        index = self.stack.currentIndex()
        if index > 0:
            self._show_page(index - 1)

    def _next(self) -> None:
        if self._thread_running():
            return

        index = self.stack.currentIndex()

        if index == 0:
            self._leave_youtube_step()
            return

        if index == 1:
            self._leave_ai_step()
            return

        self.accept()

    def _leave_youtube_step(self) -> None:
        api_key = self.api_key_edit.text().strip()

        if not api_key or api_key != self._youtube_verified_key:
            QMessageBox.warning(
                self,
                "Verifica YouTube",
                "Prueba la API key correctamente antes de continuar.",
            )
            return

        try:
            self.store.save_youtube_api_key(api_key)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "No pude guardar la API key",
                str(exc),
            )
            return

        state = self.store.load_ui_state()
        state[
            "onboarding_v016_youtube_verified"
        ] = True
        state[
            "onboarding_v016_step"
        ] = 1
        self.store.save_ui_state(state)

        self._show_page(1)

    def _leave_ai_step(self) -> None:
        choice = self._current_ai_choice()
        current = self.store.load_preferences()

        if choice == "embedded":
            runtime = resolve_llama_server(
                current.embedded_runtime_path
            )
            model = resolve_gguf_model(
                str(managed_model_path())
                if model_is_installed()
                else current.embedded_model_path
            )

            if runtime is None or model is None:
                QMessageBox.warning(
                    self,
                    "IA integrada incompleta",
                    "Descarga el modelo recomendado y comprueba que "
                    "llama-server esté instalado, o elige configurar IA "
                    "más tarde.",
                )
                return

            preferences = AppPreferences(
                ai_provider="embedded",
                ollama_base_url=current.ollama_base_url,
                ollama_model=current.ollama_model,
                embedded_runtime_path=str(runtime),
                embedded_model_path=str(model),
                embedded_ctx_size=current.embedded_ctx_size,
                embedded_threads=current.embedded_threads,
                embedded_gpu_layers=current.embedded_gpu_layers,
                remember_filters=current.remember_filters,
            )
            self.store.save_preferences(preferences)
            self.preferences = preferences

        elif choice == "ollama":
            url = self.ollama_url_edit.text().strip().rstrip("/")
            model_name = self.ollama_model_edit.text().strip()

            if self._ollama_verified != (url, model_name):
                QMessageBox.warning(
                    self,
                    "Verifica Ollama",
                    "Prueba la conexión con Ollama antes de continuar.",
                )
                return

            preferences = AppPreferences(
                ai_provider="ollama",
                ollama_base_url=url,
                ollama_model=model_name,
                embedded_runtime_path=current.embedded_runtime_path,
                embedded_model_path=current.embedded_model_path,
                embedded_ctx_size=current.embedded_ctx_size,
                embedded_threads=current.embedded_threads,
                embedded_gpu_layers=current.embedded_gpu_layers,
                remember_filters=current.remember_filters,
            )
            self.store.save_preferences(preferences)
            self.preferences = preferences

        self._ai_choice = choice

        state = self.store.load_ui_state()
        state["use_ai"] = (
            choice != "later"
        )
        state[
            "onboarding_v016_ai_choice"
        ] = choice
        state[
            "onboarding_v016_step"
        ] = 2
        self.store.save_ui_state(state)

        self._show_page(2)

    # ------------------------------------------------------------------
    # YouTube
    # ------------------------------------------------------------------
    def _toggle_api_visibility(self, visible: bool) -> None:
        self.api_key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal
            if visible
            else QLineEdit.EchoMode.Password
        )

    def _api_changed(self, _text: str) -> None:
        if (
            self.api_key_edit.text().strip()
            != self._youtube_verified_key
        ):
            self.youtube_status.setText("Aún no verificada.")
            self.youtube_status.setStyleSheet("color: #777;")

        self._refresh_youtube_continue()

    def _refresh_youtube_continue(self) -> None:
        if self.stack.currentIndex() != 0:
            return

        ready = bool(
            self.api_key_edit.text().strip()
            and self.api_key_edit.text().strip()
            == self._youtube_verified_key
        )
        self.next_button.setEnabled(
            ready and not self._thread_running()
        )

    def _test_youtube(self) -> None:
        api_key = self.api_key_edit.text().strip()
        self._youtube_verified_key = ""
        self._run_check(
            "youtube",
            api_key,
            test_youtube_api_key,
            api_key,
        )

    # ------------------------------------------------------------------
    # AI
    # ------------------------------------------------------------------
    def _current_ai_choice(self) -> str:
        if self.ollama_radio.isChecked():
            return "ollama"
        if self.later_radio.isChecked():
            return "later"
        return "embedded"

    def _ai_choice_changed(self, _checked: bool) -> None:
        self._refresh_ai_visibility()
        self._refresh_ai_continue()

    def _refresh_ai_visibility(self) -> None:
        choice = self._current_ai_choice()
        self.embedded_frame.setVisible(choice == "embedded")
        self.ollama_frame.setVisible(choice == "ollama")

    def _refresh_integrated_status(self) -> None:
        runtime = resolve_llama_server(
            self.preferences.embedded_runtime_path
        )

        if runtime is None:
            self.runtime_status.setText(
                "✗ llama-server no encontrado. "
                "Puedes elegir IA más tarde."
            )
            self.runtime_status.setStyleSheet("color: #b22222;")
        else:
            self.runtime_status.setText(
                f"✓ Detectado · {Path(runtime).name}"
            )
            self.runtime_status.setStyleSheet("color: #2e8b57;")

        model = resolve_gguf_model(
            self.preferences.embedded_model_path
        )

        if model is not None:
            size_gb = model.stat().st_size / 1024**3
            self.model_status.setText(
                f"✓ {model.name} · {size_gb:.2f} GB"
            )
            self.model_status.setStyleSheet("color: #2e8b57;")
            self.download_model_button.setText(
                "Verificar / volver a descargar"
                if model == managed_model_path()
                else "Descargar Qwen3 recomendado"
            )
        else:
            self.model_status.setText(
                "No instalado · descarga opcional (~1.3 GB)"
            )
            self.model_status.setStyleSheet("color: #777;")
            self.download_model_button.setText(
                "Descargar y configurar Qwen3"
            )

        self._refresh_ai_continue()

    def _download_integrated_model(self) -> None:
        if self._thread_running():
            return

        dialog = ModelDownloadDialog(parent=self)
        result = dialog.exec()

        if (
            result == QDialog.DialogCode.Accepted
            and dialog.result_path
        ):
            self.preferences = self.store.load_preferences()
            self._refresh_integrated_status()

    def _ollama_values_changed(self, _text: str) -> None:
        current = (
            self.ollama_url_edit.text().strip().rstrip("/"),
            self.ollama_model_edit.text().strip(),
        )

        if self._ollama_verified != current:
            self.ollama_status.setText("Aún no verificado.")
            self.ollama_status.setStyleSheet("color: #777;")

        self._refresh_ai_continue()

    def _test_ollama(self) -> None:
        url = self.ollama_url_edit.text().strip().rstrip("/")
        model = self.ollama_model_edit.text().strip()
        self._ollama_verified = None

        self._run_check(
            "ollama",
            (url, model),
            test_ollama_connection,
            url,
            model,
        )

    def _refresh_ai_continue(self) -> None:
        if self.stack.currentIndex() != 1:
            return

        choice = self._current_ai_choice()

        if choice == "later":
            ready = True
        elif choice == "ollama":
            current = (
                self.ollama_url_edit.text().strip().rstrip("/"),
                self.ollama_model_edit.text().strip(),
            )
            ready = (
                bool(current[0] and current[1])
                and current == self._ollama_verified
            )
        else:
            ready = (
                resolve_llama_server(
                    self.preferences.embedded_runtime_path
                )
                is not None
                and resolve_gguf_model(
                    self.preferences.embedded_model_path
                )
                is not None
            )

        self.next_button.setEnabled(
            ready and not self._thread_running()
        )

    # ------------------------------------------------------------------
    # Async connection checks
    # ------------------------------------------------------------------
    def _thread_running(self) -> bool:
        if self._thread is None:
            return False

        try:
            return self._thread.isRunning()
        except RuntimeError:
            self._thread = None
            self._worker = None
            return False

    def _set_busy(self, busy: bool) -> None:
        self.youtube_test_button.setDisabled(busy)
        self.ollama_test_button.setDisabled(busy)
        self.download_model_button.setDisabled(busy)
        self.back_button.setDisabled(busy)
        self.cancel_button.setDisabled(busy)

        if busy:
            self.next_button.setDisabled(True)
        else:
            if self.stack.currentIndex() == 0:
                self._refresh_youtube_continue()
            elif self.stack.currentIndex() == 1:
                self._refresh_ai_continue()

    def _run_check(
        self,
        kind: str,
        value,
        fn,
        *args,
    ) -> None:
        if self._thread_running():
            return

        self._check_kind = kind
        self._check_value = value

        if kind == "youtube":
            self.youtube_status.setText("Probando...")
            self.youtube_status.setStyleSheet("")
        else:
            self.ollama_status.setText("Probando...")
            self.ollama_status.setStyleSheet("")

        self._set_busy(True)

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
        ok = bool(result.get("ok"))
        message = str(result.get("message", "Sin detalles."))

        if self._check_kind == "youtube":
            self.youtube_status.setText(
                ("✓ " if ok else "⚠ ") + message
            )
            self.youtube_status.setStyleSheet(
                "color: #2e8b57;" if ok else "color: #b8860b;"
            )

            current = self.api_key_edit.text().strip()
            if ok and current == self._check_value:
                self._youtube_verified_key = current

        elif self._check_kind == "ollama":
            self.ollama_status.setText(
                ("✓ " if ok else "⚠ ") + message
            )
            self.ollama_status.setStyleSheet(
                "color: #2e8b57;" if ok else "color: #b8860b;"
            )

            current = (
                self.ollama_url_edit.text().strip().rstrip("/"),
                self.ollama_model_edit.text().strip(),
            )
            if ok and current == self._check_value:
                self._ollama_verified = current

    @Slot(str)
    def _on_check_failure(self, traceback_text: str) -> None:
        last = (
            traceback_text.strip().splitlines()[-1]
            if traceback_text.strip()
            else "Error desconocido"
        )

        if self._check_kind == "youtube":
            self.youtube_status.setText("✗ " + last)
            self.youtube_status.setStyleSheet("color: #b22222;")
        elif self._check_kind == "ollama":
            self.ollama_status.setText("✗ " + last)
            self.ollama_status.setStyleSheet("color: #b22222;")

    @Slot()
    def _on_check_finished(self) -> None:
        self._thread = None
        self._worker = None
        self._check_kind = None
        self._check_value = None
        self._set_busy(False)

    # ------------------------------------------------------------------
    # Summary / close
    # ------------------------------------------------------------------
    def _refresh_ready_summary(self) -> None:
        self.ready_youtube.setText(
            "✓ Configurada y verificada"
        )
        self.ready_youtube.setStyleSheet("color: #2e8b57;")

        if self._ai_choice == "embedded":
            self.ready_ai.setText(
                f"✓ Integrada · {QWEN_MODEL_LABEL}"
            )
            self.ready_ai.setStyleSheet("color: #2e8b57;")
        elif self._ai_choice == "ollama":
            self.ready_ai.setText(
                "✓ Ollama · "
                + self.ollama_model_edit.text().strip()
            )
            self.ready_ai.setStyleSheet("color: #2e8b57;")
        else:
            self.ready_ai.setText(
                "No configurada · puedes hacerlo más tarde"
            )
            self.ready_ai.setStyleSheet("color: #777;")

        profiles = list_profiles()
        profile = (
            self.initial_profile
            if self.initial_profile in profiles
            else (
                "programming"
                if "programming" in profiles
                else (
                    profiles[0]
                    if profiles
                    else "Sin perfiles disponibles"
                )
            )
        )
        self.ready_profile.setText(profile)

    def closeEvent(self, event) -> None:
        if self._thread_running():
            QMessageBox.information(
                self,
                "Primer inicio",
                "Espera a que termine la prueba de conexión.",
            )
            event.ignore()
            return

        event.accept()
