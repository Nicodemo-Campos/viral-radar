from __future__ import annotations

import threading
import traceback

from PySide6.QtCore import (
    QObject,
    QThread,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from app.ai.model_manager import (
    DownloadCancelledError,
    QWEN_MODEL_LABEL,
    download_recommended_model,
)


class ModelDownloadWorker(
    QObject
):
    progress = Signal(
        int,
        object,
    )
    finished = Signal(
        object
    )
    failed = Signal(
        str
    )
    done = Signal()

    def __init__(
        self,
        cancel_event: threading.Event,
    ):
        super().__init__()
        self.cancel_event = (
            cancel_event
        )

    @Slot()
    def run(
        self,
    ) -> None:
        try:
            result = (
                download_recommended_model(
                    progress=lambda current, total:
                        self.progress.emit(
                            current,
                            total,
                        ),
                    cancel_event=(
                        self.cancel_event
                    ),
                )
            )

            self.finished.emit(
                result
            )

        except DownloadCancelledError:
            self.failed.emit(
                "Descarga cancelada."
            )

        except Exception:
            self.failed.emit(
                traceback.format_exc()
            )

        finally:
            self.done.emit()


class ModelDownloadDialog(
    QDialog
):
    def __init__(
        self,
        parent=None,
    ):
        super().__init__(
            parent
        )

        self.result_path = None
        self._thread: (
            QThread
            | None
        ) = None
        self._worker = None
        self._cancel_event = (
            threading.Event()
        )

        self.setWindowTitle(
            "Descargar IA integrada"
        )
        self.resize(
            560,
            210,
        )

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
            f"Modelo recomendado: {QWEN_MODEL_LABEL}"
        )
        font = title.font()
        font.setBold(
            True
        )
        font.setPointSize(
            font.pointSize()
            + 2
        )
        title.setFont(
            font
        )

        note = QLabel(
            "El modelo se descarga desde Hugging Face y se guarda en "
            "%LOCALAPPDATA%\\ViralRadar\\models. "
            "La descarga puede reanudarse si se interrumpe."
        )
        note.setWordWrap(
            True
        )

        self.progress = (
            QProgressBar()
        )
        self.progress.setRange(
            0,
            100
        )

        self.status = QLabel(
            "Preparando descarga..."
        )
        self.status.setWordWrap(
            True
        )

        self.cancel_button = QPushButton(
            "Cancelar"
        )
        self.cancel_button.clicked.connect(
            self._cancel
        )

        row = QHBoxLayout()
        row.addStretch(
            1
        )
        row.addWidget(
            self.cancel_button
        )

        root.addWidget(
            title
        )
        root.addWidget(
            note
        )
        root.addWidget(
            self.progress
        )
        root.addWidget(
            self.status
        )
        root.addLayout(
            row
        )

        self._start()

    def _start(
        self,
    ) -> None:
        thread = QThread(
            self
        )

        worker = (
            ModelDownloadWorker(
                self._cancel_event
            )
        )

        worker.moveToThread(
            thread
        )

        thread.started.connect(
            worker.run
        )
        worker.progress.connect(
            self._on_progress,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.finished.connect(
            self._on_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.failed.connect(
            self._on_failed,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.done.connect(
            thread.quit
        )
        worker.done.connect(
            worker.deleteLater
        )
        thread.finished.connect(
            self._cleanup,
            Qt.ConnectionType.QueuedConnection,
        )
        thread.finished.connect(
            thread.deleteLater
        )

        self._thread = (
            thread
        )
        self._worker = (
            worker
        )

        thread.start()

    @Slot(int, object)
    def _on_progress(
        self,
        current: int,
        total,
    ) -> None:
        if total:
            percent = int(
                max(
                    0,
                    min(
                        100,
                        current
                        * 100
                        / total,
                    ),
                )
            )

            self.progress.setValue(
                percent
            )

            self.status.setText(
                f"{current / 1024**2:.0f} MB / "
                f"{total / 1024**2:.0f} MB"
            )
        else:
            self.progress.setRange(
                0,
                0
            )
            self.status.setText(
                f"{current / 1024**2:.0f} MB descargados"
            )

    @Slot(object)
    def _on_finished(
        self,
        result,
    ) -> None:
        self.result_path = (
            result.path
        )

        self.progress.setRange(
            0,
            100
        )
        self.progress.setValue(
            100
        )

        self.status.setText(
            "✓ Modelo descargado y SHA256 verificado."
        )

        self.cancel_button.setText(
            "Cerrar"
        )
        self.cancel_button.clicked.disconnect()
        self.cancel_button.clicked.connect(
            self.accept
        )

    @Slot(str)
    def _on_failed(
        self,
        detail: str,
    ) -> None:
        if (
            detail.strip()
            == "Descarga cancelada."
        ):
            self.status.setText(
                "Descarga pausada. Puedes reanudarla más tarde."
            )
            self.cancel_button.setText(
                "Cerrar"
            )
            self.cancel_button.clicked.disconnect()
            self.cancel_button.clicked.connect(
                self.reject
            )
            return

        self.status.setText(
            "La descarga falló."
        )

        message = QMessageBox(
            self
        )
        message.setIcon(
            QMessageBox.Icon.Critical
        )
        message.setWindowTitle(
            "Descarga del modelo"
        )
        message.setText(
            "No pude descargar o verificar el modelo."
        )
        message.setDetailedText(
            detail
        )
        message.exec()

        self.cancel_button.setText(
            "Cerrar"
        )
        self.cancel_button.clicked.disconnect()
        self.cancel_button.clicked.connect(
            self.reject
        )

    @Slot()
    def _cleanup(
        self,
    ) -> None:
        self._thread = None
        self._worker = None

    def _cancel(
        self,
    ) -> None:
        if (
            self._thread
            and self._thread.isRunning()
        ):
            self._cancel_event.set()
            self.cancel_button.setDisabled(
                True
            )
            self.status.setText(
                "Cancelando..."
            )
            return

        self.reject()

    def closeEvent(
        self,
        event,
    ) -> None:
        if (
            self._thread
            and self._thread.isRunning()
        ):
            self._cancel_event.set()
            event.ignore()
            return

        event.accept()
