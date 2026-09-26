from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import (
    Qt,
    QThread,
    QUrl,
    Slot,
)
from PySide6.QtGui import (
    QDesktopServices,
    QFont,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from app.diagnostics import (
    backups_dir,
    create_database_backup,
    logs_dir,
    run_health_checks,
)
from app.gui.worker import AsyncWorker


class DiagnosticsDialog(QDialog):
    def __init__(
        self,
        parent=None,
    ):
        super().__init__(
            parent
        )

        self._thread: QThread | None = None
        self._worker: AsyncWorker | None = None
        self._action: str | None = None

        self.setWindowTitle(
            "Diagnóstico · Viral Radar"
        )
        self.resize(
            720,
            470,
        )

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(
            self
        )
        root.setContentsMargins(
            18,
            18,
            18,
            18,
        )
        root.setSpacing(
            12
        )

        title = QLabel(
            "Estado del sistema"
        )

        font = QFont()
        font.setPointSize(
            15
        )
        font.setBold(
            True
        )
        title.setFont(
            font
        )

        subtitle = QLabel(
            "Comprueba YouTube, el motor de IA y SQLite. "
            "El diagnóstico de YouTube usa videos.list, no search.list."
        )
        subtitle.setWordWrap(
            True
        )
        subtitle.setStyleSheet(
            "color: #777;"
        )

        root.addWidget(
            title
        )
        root.addWidget(
            subtitle
        )

        self.youtube_status = (
            self._status_card(
                "YouTube API"
            )
        )
        self.ai_status = (
            self._status_card(
                "Motor de IA"
            )
        )
        self.db_status = (
            self._status_card(
                "SQLite"
            )
        )

        root.addWidget(
            self.youtube_status[
                "frame"
            ]
        )
        root.addWidget(
            self.ai_status[
                "frame"
            ]
        )
        root.addWidget(
            self.db_status[
                "frame"
            ]
        )

        actions = QHBoxLayout()

        self.run_button = QPushButton(
            "🩺 Ejecutar diagnóstico"
        )
        self.backup_button = QPushButton(
            "💾 Crear backup"
        )
        self.logs_button = QPushButton(
            "📁 Abrir logs"
        )
        self.backups_button = QPushButton(
            "📁 Abrir backups"
        )

        self.run_button.clicked.connect(
            self._run_health
        )
        self.backup_button.clicked.connect(
            self._create_backup
        )
        self.logs_button.clicked.connect(
            lambda:
                self._open_folder(
                    logs_dir()
                )
        )
        self.backups_button.clicked.connect(
            lambda:
                self._open_folder(
                    backups_dir()
                )
        )

        actions.addWidget(
            self.run_button
        )
        actions.addWidget(
            self.backup_button
        )
        actions.addWidget(
            self.logs_button
        )
        actions.addWidget(
            self.backups_button
        )
        actions.addStretch(
            1
        )

        root.addLayout(
            actions
        )

        self.info_label = QLabel(
            "Listo."
        )
        self.info_label.setWordWrap(
            True
        )
        self.info_label.setStyleSheet(
            "color: #777;"
        )

        root.addWidget(
            self.info_label
        )
        root.addStretch(
            1
        )

        close_button = QPushButton(
            "Cerrar"
        )
        close_button.clicked.connect(
            self.accept
        )

        bottom = QHBoxLayout()
        bottom.addStretch(
            1
        )
        bottom.addWidget(
            close_button
        )

        root.addLayout(
            bottom
        )

    def _status_card(
        self,
        title: str,
    ) -> dict:
        frame = QFrame()
        frame.setFrameShape(
            QFrame.Shape.StyledPanel
        )

        layout = QHBoxLayout(
            frame
        )
        layout.setContentsMargins(
            12,
            10,
            12,
            10,
        )

        title_label = QLabel(
            title
        )
        font = QFont()
        font.setBold(
            True
        )
        title_label.setFont(
            font
        )

        value = QLabel(
            "Sin comprobar."
        )
        value.setWordWrap(
            True
        )
        value.setStyleSheet(
            "color: #777;"
        )

        layout.addWidget(
            title_label
        )
        layout.addSpacing(
            10
        )
        layout.addWidget(
            value,
            1,
        )

        return {
            "frame": frame,
            "value": value,
        }

    def _thread_running(
        self,
    ) -> bool:
        if self._thread is None:
            return False

        try:
            return (
                self._thread.isRunning()
            )
        except RuntimeError:
            self._thread = None
            self._worker = None
            return False

    def _set_busy(
        self,
        busy: bool,
    ) -> None:
        self.run_button.setDisabled(
            busy
        )
        self.backup_button.setDisabled(
            busy
        )

    def _run_job(
        self,
        action: str,
        fn,
    ) -> None:
        if self._thread_running():
            return

        self._action = action
        self._set_busy(
            True
        )

        if action == "health":
            self.info_label.setText(
                "Ejecutando diagnóstico..."
            )
        else:
            self.info_label.setText(
                "Creando backup..."
            )

        thread = QThread(
            self
        )
        worker = AsyncWorker(
            fn
        )

        worker.moveToThread(
            thread
        )

        thread.started.connect(
            worker.run
        )
        worker.finished.connect(
            self._on_success,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.failed.connect(
            self._on_failure,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.done.connect(
            thread.quit
        )
        worker.done.connect(
            worker.deleteLater
        )
        thread.finished.connect(
            self._on_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        thread.finished.connect(
            thread.deleteLater
        )

        self._thread = thread
        self._worker = worker

        thread.start()

    def _run_health(
        self,
    ) -> None:
        self._run_job(
            "health",
            run_health_checks,
        )

    def _create_backup(
        self,
    ) -> None:
        self._run_job(
            "backup",
            create_database_backup,
        )

    @Slot(object)
    def _on_success(
        self,
        result,
    ) -> None:
        if (
            self._action
            == "health"
        ):
            self._apply_health(
                result
            )
            self.info_label.setText(
                "Diagnóstico completado."
            )
            return

        if (
            self._action
            == "backup"
        ):
            ok = bool(
                result.get(
                    "ok"
                )
            )

            self.info_label.setText(
                str(
                    result.get(
                        "message",
                        "",
                    )
                )
            )

            if ok:
                path = result.get(
                    "path"
                )
                if path:
                    self.info_label.setText(
                        "Backup creado: "
                        + str(
                            path
                        )
                    )

    @Slot(str)
    def _on_failure(
        self,
        traceback_text: str,
    ) -> None:
        self.info_label.setText(
            "La operación de diagnóstico falló."
        )

        message = QMessageBox(
            self
        )
        message.setIcon(
            QMessageBox.Icon.Critical
        )
        message.setWindowTitle(
            "Diagnóstico"
        )
        message.setText(
            "No pude completar la operación."
        )
        message.setDetailedText(
            traceback_text
        )
        message.exec()

    @Slot()
    def _on_finished(
        self,
    ) -> None:
        self._thread = None
        self._worker = None
        self._action = None
        self._set_busy(
            False
        )

    def _apply_health(
        self,
        result: dict,
    ) -> None:
        mapping = {
            "youtube": self.youtube_status,
            "ai": self.ai_status,
            "database": self.db_status,
        }

        for key, widgets in mapping.items():
            item = result.get(
                key,
                {},
            )

            level = item.get(
                "level",
                "warn",
            )

            message = str(
                item.get(
                    "message",
                    "Sin detalles.",
                )
            )

            prefix = {
                "ok": "● ",
                "warn": "● ",
                "error": "● ",
            }.get(
                level,
                "● ",
            )

            widgets[
                "value"
            ].setText(
                prefix
                + message
            )

            widgets[
                "value"
            ].setStyleSheet(
                {
                    "ok": (
                        "color: #2e8b57;"
                    ),
                    "warn": (
                        "color: #b8860b;"
                    ),
                    "error": (
                        "color: #b22222;"
                    ),
                }.get(
                    level,
                    "color: #777;",
                )
            )

        self.info_label.setText(
            "Log: "
            + str(
                result.get(
                    "log_path",
                    "",
                )
            )
        )

    def _open_folder(
        self,
        path: Path,
    ) -> None:
        path.mkdir(
            parents=True,
            exist_ok=True,
        )

        QDesktopServices.openUrl(
            QUrl.fromLocalFile(
                str(
                    path
                )
            )
        )

    def closeEvent(
        self,
        event,
    ) -> None:
        if self._thread_running():
            QMessageBox.information(
                self,
                "Diagnóstico",
                "Espera a que termine la operación actual.",
            )
            event.ignore()
            return

        event.accept()
