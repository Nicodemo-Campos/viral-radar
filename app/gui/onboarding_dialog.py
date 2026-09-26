from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from app.config import SettingsStore
from app.gui.settings_dialog import (
    SettingsDialog,
)


class OnboardingDialog(
    QDialog
):
    def __init__(
        self,
        parent=None,
    ):
        super().__init__(
            parent
        )

        self.store = (
            SettingsStore()
        )

        self.setWindowTitle(
            "Bienvenido a Viral Radar"
        )
        self.resize(
            600,
            330,
        )

        root = QVBoxLayout(
            self
        )
        root.setContentsMargins(
            24,
            24,
            24,
            24,
        )
        root.setSpacing(
            14
        )

        title = QLabel(
            "Viral Radar está listo"
        )
        font = title.font()
        font.setBold(
            True
        )
        font.setPointSize(
            font.pointSize()
            + 4
        )
        title.setFont(
            font
        )

        text = QLabel(
            "Antes de descubrir contenido necesitas tu propia API key "
            "de YouTube. La aplicación se distribuye sin ninguna API key.\n\n"
            "También puedes elegir IA integrada (Qwen3, descarga opcional) "
            "u Ollama externo. Tus datos se guardan en "
            "%LOCALAPPDATA%\\ViralRadar."
        )
        text.setWordWrap(
            True
        )

        privacy = QLabel(
            "La API key se guarda en el Administrador de credenciales "
            "de Windows; no dentro de ViralRadar.exe."
        )
        privacy.setWordWrap(
            True
        )
        privacy.setStyleSheet(
            "color: #777;"
        )

        configure = QPushButton(
            "⚙ Configurar ahora"
        )
        configure.setMinimumHeight(
            40
        )
        configure.clicked.connect(
            self._open_settings
        )

        later = QPushButton(
            "Más tarde"
        )
        later.setMinimumHeight(
            40
        )
        later.clicked.connect(
            self.accept
        )

        row = QHBoxLayout()
        row.addWidget(
            configure
        )
        row.addWidget(
            later
        )
        row.addStretch(
            1
        )

        root.addWidget(
            title
        )
        root.addWidget(
            text
        )
        root.addWidget(
            privacy
        )
        root.addStretch(
            1
        )
        root.addLayout(
            row
        )

    def _open_settings(
        self,
    ) -> None:
        dialog = SettingsDialog(
            store=self.store,
            parent=self,
        )

        if (
            dialog.exec()
            == QDialog.DialogCode.Accepted
        ):
            self.accept()
