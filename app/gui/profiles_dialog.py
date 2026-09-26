from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.profiles.models import SearchProfile
from app.profiles.store import (
    ProfileAlreadyExistsError,
    ProfileStore,
    ProfileStoreError,
)


def _lines(
    text: str,
) -> list[str]:
    return [
        line.strip()
        for line
        in text.splitlines()
        if line.strip()
    ]


def _join_lines(
    values: list[str],
) -> str:
    return "\n".join(
        values
    )


class ProfilesDialog(QDialog):
    def __init__(
        self,
        *,
        selected_profile: str | None = None,
        parent=None,
    ):
        super().__init__(
            parent
        )

        self.store = ProfileStore()
        self._current_name: str | None = None
        self._dirty = False
        self._loading_form = False
        self.changed = False
        self.selected_profile_name = (
            selected_profile
        )

        self.setWindowTitle(
            "Perfiles · Viral Radar"
        )
        self.resize(
            1060,
            760,
        )

        self._build_ui()
        self._reload_list(
            preferred=selected_profile
        )

    # -------------------------------------------------------------
    # UI
    # -------------------------------------------------------------
    def _build_ui(
        self,
    ) -> None:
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
            10
        )

        title = QLabel(
            "Perfiles de búsqueda"
        )

        title_font = QFont()
        title_font.setPointSize(
            16
        )
        title_font.setBold(
            True
        )
        title.setFont(
            title_font
        )

        subtitle = QLabel(
            "Cada perfil define qué busca YouTube y cómo decide la IA "
            "si un video pertenece al nicho. Los cambios del perfil "
            "invalidan automáticamente su caché semántico cuando corresponde."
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

        body = QHBoxLayout()
        body.setSpacing(
            12
        )

        # ---------------------------------------------------------
        # Lista izquierda
        # ---------------------------------------------------------
        left = QFrame()
        left.setFrameShape(
            QFrame.Shape.StyledPanel
        )
        left.setMinimumWidth(
            220
        )
        left.setMaximumWidth(
            280
        )

        left_layout = QVBoxLayout(
            left
        )
        left_layout.setContentsMargins(
            10,
            10,
            10,
            10,
        )

        list_title = QLabel(
            "Perfiles"
        )
        font = QFont()
        font.setBold(
            True
        )
        list_title.setFont(
            font
        )

        self.profile_list = QListWidget()
        self.profile_list.currentTextChanged.connect(
            self._selection_changed
        )

        self.new_button = QPushButton(
            "+ Nuevo"
        )
        self.duplicate_button = QPushButton(
            "Duplicar"
        )
        self.delete_button = QPushButton(
            "Eliminar"
        )

        self.new_button.clicked.connect(
            self._new_profile
        )
        self.duplicate_button.clicked.connect(
            self._duplicate_profile
        )
        self.delete_button.clicked.connect(
            self._delete_profile
        )

        left_layout.addWidget(
            list_title
        )
        left_layout.addWidget(
            self.profile_list,
            1,
        )

        row = QHBoxLayout()
        row.addWidget(
            self.new_button
        )
        row.addWidget(
            self.duplicate_button
        )
        left_layout.addLayout(
            row
        )
        left_layout.addWidget(
            self.delete_button
        )

        body.addWidget(
            left
        )

        # ---------------------------------------------------------
        # Formulario derecho
        # ---------------------------------------------------------
        scroll = QScrollArea()
        scroll.setWidgetResizable(
            True
        )
        scroll.setFrameShape(
            QFrame.Shape.StyledPanel
        )

        content = QWidget()
        form = QVBoxLayout(
            content
        )
        form.setContentsMargins(
            14,
            14,
            14,
            14,
        )
        form.setSpacing(
            12
        )

        self.name_edit = (
            self._text_area(
                height=34,
                single_line=True,
            )
        )

        self.description_edit = (
            self._text_area(
                height=85
            )
        )

        self.search_queries_edit = (
            self._text_area(
                height=125
            )
        )

        self.topic_signals_edit = (
            self._text_area(
                height=125
            )
        )

        self.keywords_edit = (
            self._text_area(
                height=95
            )
        )

        self.exclude_edit = (
            self._text_area(
                height=95
            )
        )

        self.languages_edit = (
            self._text_area(
                height=70
            )
        )

        self.regions_edit = (
            self._text_area(
                height=70
            )
        )

        self.published_hours_spin = QSpinBox()
        self.published_hours_spin.setRange(
            1,
            24 * 365,
        )

        self.max_duration_spin = QSpinBox()
        self.max_duration_spin.setRange(
            1,
            240,
        )
        self.max_duration_spin.setSuffix(
            " s"
        )

        self.min_views_spin = QSpinBox()
        self.min_views_spin.setRange(
            0,
            2_000_000_000,
        )
        self.min_views_spin.setSingleStep(
            100
        )

        self.viral_min_spin = QDoubleSpinBox()
        self.viral_min_spin.setRange(
            0,
            100,
        )
        self.viral_min_spin.setDecimals(
            1
        )

        self.niche_min_spin = QDoubleSpinBox()
        self.niche_min_spin.setRange(
            0,
            100,
        )
        self.niche_min_spin.setDecimals(
            1
        )

        self.llm_limit_spin = QSpinBox()
        self.llm_limit_spin.setRange(
            1,
            100,
        )

        self.max_queries_spin = QSpinBox()
        self.max_queries_spin.setRange(
            1,
            20,
        )

        form.addWidget(
            self._section_label(
                "Identidad"
            )
        )

        form.addWidget(
            self._field(
                "Nombre",
                self.name_edit,
                (
                    "También es el nombre del archivo YAML. "
                    "Solo letras, números, - y _."
                ),
            )
        )

        form.addWidget(
            self._field(
                "Descripción",
                self.description_edit,
                (
                    "Contexto general del nicho. "
                    "La IA recibe esta descripción."
                ),
            )
        )

        form.addWidget(
            self._section_label(
                "Descubrimiento"
            )
        )

        form.addWidget(
            self._field(
                "Search queries",
                self.search_queries_edit,
                (
                    "Una consulta de YouTube por línea. "
                    "Estas sí consumen search.list durante Refresh."
                ),
            )
        )

        form.addWidget(
            self._field(
                "Topic signals",
                self.topic_signals_edit,
                (
                    "Una señal semántica por línea. "
                    "Sirven para que la IA entienda el nicho."
                ),
            )
        )

        form.addWidget(
            self._field(
                "Keywords legacy",
                self.keywords_edit,
                (
                    "Compatibilidad con perfiles antiguos. "
                    "Si Search queries está vacío, Viral Radar puede usar estas."
                ),
            )
        )

        form.addWidget(
            self._field(
                "Excluir",
                self.exclude_edit,
                "Una frase/keyword por línea.",
            )
        )

        form.addWidget(
            self._section_label(
                "Idiomas y regiones"
            )
        )

        two = QHBoxLayout()

        two.addWidget(
            self._field(
                "Idiomas",
                self.languages_edit,
                "Ej.: en, es. Uno por línea.",
            ),
            1,
        )

        two.addWidget(
            self._field(
                "Regiones",
                self.regions_edit,
                "Ej.: US, ES, MX, AR. Una por línea.",
            ),
            1,
        )

        two_widget = QWidget()
        two_widget.setLayout(
            two
        )
        form.addWidget(
            two_widget
        )

        form.addWidget(
            self._section_label(
                "Límites y scoring"
            )
        )

        grid = QGridLayout()
        grid.setHorizontalSpacing(
            14
        )
        grid.setVerticalSpacing(
            8
        )

        controls = [
            (
                "Ventana de publicación",
                self.published_hours_spin,
                "horas",
            ),
            (
                "Duración máxima",
                self.max_duration_spin,
                "",
            ),
            (
                "Views mínimas",
                self.min_views_spin,
                "",
            ),
            (
                "Viral mínimo",
                self.viral_min_spin,
                "",
            ),
            (
                "Nicho mínimo",
                self.niche_min_spin,
                "",
            ),
            (
                "Candidatos IA máx.",
                self.llm_limit_spin,
                "",
            ),
            (
                "Queries por refresh",
                self.max_queries_spin,
                "",
            ),
        ]

        for index, (
            label,
            widget,
            suffix,
        ) in enumerate(
            controls
        ):
            row = index // 2
            col = (
                index % 2
            ) * 2

            label_widget = QLabel(
                label
            )

            if suffix:
                widget.setSuffix(
                    f" {suffix}"
                )

            grid.addWidget(
                label_widget,
                row,
                col,
            )
            grid.addWidget(
                widget,
                row,
                col + 1,
            )

        form.addLayout(
            grid
        )

        form.addStretch(
            1
        )

        scroll.setWidget(
            content
        )
        body.addWidget(
            scroll,
            1,
        )

        root.addLayout(
            body,
            1,
        )

        # ---------------------------------------------------------
        # Bottom
        # ---------------------------------------------------------
        bottom = QHBoxLayout()

        self.status_label = QLabel(
            "Selecciona un perfil."
        )
        self.status_label.setStyleSheet(
            "color: #777;"
        )
        self.status_label.setWordWrap(
            True
        )

        self.save_button = QPushButton(
            "Guardar cambios"
        )
        self.save_button.setMinimumHeight(
            36
        )
        self.save_button.clicked.connect(
            self._save_current
        )

        close_button = QPushButton(
            "Cerrar"
        )
        close_button.setMinimumHeight(
            36
        )
        close_button.clicked.connect(
            self.close
        )

        bottom.addWidget(
            self.status_label,
            1,
        )
        bottom.addWidget(
            self.save_button
        )
        bottom.addWidget(
            close_button
        )

        root.addLayout(
            bottom
        )

        self._connect_dirty_signals()

    def _text_area(
        self,
        *,
        height: int,
        single_line: bool = False,
    ) -> QPlainTextEdit:
        widget = QPlainTextEdit()
        widget.setFixedHeight(
            height
        )

        if single_line:
            widget.setTabChangesFocus(
                True
            )

        return widget

    def _section_label(
        self,
        text: str,
    ) -> QLabel:
        label = QLabel(
            text
        )

        font = QFont()
        font.setPointSize(
            11
        )
        font.setBold(
            True
        )
        label.setFont(
            font
        )

        return label

    def _field(
        self,
        label: str,
        widget,
        help_text: str = "",
    ) -> QWidget:
        frame = QFrame()
        frame.setFrameShape(
            QFrame.Shape.StyledPanel
        )

        layout = QVBoxLayout(
            frame
        )
        layout.setContentsMargins(
            10,
            8,
            10,
            8,
        )
        layout.setSpacing(
            5
        )

        title = QLabel(
            label
        )
        font = QFont()
        font.setBold(
            True
        )
        title.setFont(
            font
        )

        layout.addWidget(
            title
        )
        layout.addWidget(
            widget
        )

        if help_text:
            help_label = QLabel(
                help_text
            )
            help_label.setWordWrap(
                True
            )
            help_label.setStyleSheet(
                "color: #777;"
            )
            layout.addWidget(
                help_label
            )

        return frame

    def _connect_dirty_signals(
        self,
    ) -> None:
        text_widgets = (
            self.name_edit,
            self.description_edit,
            self.search_queries_edit,
            self.topic_signals_edit,
            self.keywords_edit,
            self.exclude_edit,
            self.languages_edit,
            self.regions_edit,
        )

        for widget in text_widgets:
            widget.textChanged.connect(
                self._mark_dirty
            )

        spin_widgets = (
            self.published_hours_spin,
            self.max_duration_spin,
            self.min_views_spin,
            self.viral_min_spin,
            self.niche_min_spin,
            self.llm_limit_spin,
            self.max_queries_spin,
        )

        for widget in spin_widgets:
            widget.valueChanged.connect(
                self._mark_dirty
            )

    # -------------------------------------------------------------
    # Load / save
    # -------------------------------------------------------------
    def _reload_list(
        self,
        *,
        preferred: str | None = None,
    ) -> None:
        self.profile_list.blockSignals(
            True
        )
        self.profile_list.clear()

        names = self.store.list_names()

        self.profile_list.addItems(
            names
        )
        self.profile_list.blockSignals(
            False
        )

        if not names:
            self._clear_form()
            return

        wanted = (
            preferred
            if preferred in names
            else names[0]
        )

        matches = self.profile_list.findItems(
            wanted,
            Qt.MatchFlag.MatchExactly,
        )

        if matches:
            self.profile_list.setCurrentItem(
                matches[0]
            )
        else:
            self.profile_list.setCurrentRow(
                0
            )

    def _selection_changed(
        self,
        name: str,
    ) -> None:
        if self._loading_form:
            return

        if (
            self._dirty
            and self._current_name
            and name != self._current_name
        ):
            choice = QMessageBox.question(
                self,
                "Cambios sin guardar",
                (
                    f"Hay cambios sin guardar en "
                    f"'{self._current_name}'.\n\n"
                    "¿Guardarlos antes de cambiar de perfil?"
                ),
                (
                    QMessageBox.StandardButton.Save
                    | QMessageBox.StandardButton.Discard
                    | QMessageBox.StandardButton.Cancel
                ),
                QMessageBox.StandardButton.Save,
            )

            if (
                choice
                == QMessageBox.StandardButton.Cancel
            ):
                self._loading_form = True

                matches = (
                    self.profile_list
                    .findItems(
                        self._current_name,
                        Qt.MatchFlag.MatchExactly,
                    )
                )

                if matches:
                    self.profile_list.setCurrentItem(
                        matches[0]
                    )

                self._loading_form = False
                return

            if (
                choice
                == QMessageBox.StandardButton.Save
            ):
                if not self._save_current():
                    self._loading_form = True

                    matches = (
                        self.profile_list
                        .findItems(
                            self._current_name,
                            Qt.MatchFlag.MatchExactly,
                        )
                    )

                    if matches:
                        self.profile_list.setCurrentItem(
                            matches[0]
                        )

                    self._loading_form = False
                    return

        if name:
            self._load_profile(
                name
            )

    def _load_profile(
        self,
        name: str,
    ) -> None:
        try:
            profile = self.store.load(
                name
            )
        except ProfileStoreError as exc:
            QMessageBox.critical(
                self,
                "Perfil inválido",
                str(exc),
            )
            return

        self._loading_form = True

        self.name_edit.setPlainText(
            profile.name
        )
        self.description_edit.setPlainText(
            profile.description
        )
        self.search_queries_edit.setPlainText(
            _join_lines(
                profile.search_queries
            )
        )
        self.topic_signals_edit.setPlainText(
            _join_lines(
                profile.topic_signals
            )
        )
        self.keywords_edit.setPlainText(
            _join_lines(
                profile.keywords
            )
        )
        self.exclude_edit.setPlainText(
            _join_lines(
                profile.exclude_keywords
            )
        )
        self.languages_edit.setPlainText(
            _join_lines(
                profile.languages
            )
        )
        self.regions_edit.setPlainText(
            _join_lines(
                profile.regions
            )
        )

        self.published_hours_spin.setValue(
            profile.published_within_hours
        )
        self.max_duration_spin.setValue(
            profile.max_duration_seconds
        )
        self.min_views_spin.setValue(
            profile.min_views
        )
        self.viral_min_spin.setValue(
            profile.viral_score_min
        )
        self.niche_min_spin.setValue(
            profile.niche_score_min
        )
        self.llm_limit_spin.setValue(
            profile.llm_candidate_limit
        )
        self.max_queries_spin.setValue(
            profile.max_search_queries_per_run
        )

        self._current_name = (
            profile.name
        )
        self.selected_profile_name = (
            profile.name
        )
        self._dirty = False
        self._loading_form = False

        self.status_label.setText(
            f"Editando: profiles/{profile.name}.yaml"
        )

    def _profile_from_form(
        self,
    ) -> SearchProfile:
        name = (
            self.name_edit
            .toPlainText()
            .strip()
        )

        # valida nombre/archivo antes de Pydantic.
        self.store.validate_name(
            name
        )

        return SearchProfile(
            name=name,
            description=(
                self.description_edit
                .toPlainText()
                .strip()
            ),
            search_queries=_lines(
                self.search_queries_edit
                .toPlainText()
            ),
            topic_signals=_lines(
                self.topic_signals_edit
                .toPlainText()
            ),
            keywords=_lines(
                self.keywords_edit
                .toPlainText()
            ),
            exclude_keywords=_lines(
                self.exclude_edit
                .toPlainText()
            ),
            languages=_lines(
                self.languages_edit
                .toPlainText()
            ),
            regions=_lines(
                self.regions_edit
                .toPlainText()
            ),
            published_within_hours=(
                self.published_hours_spin.value()
            ),
            max_duration_seconds=(
                self.max_duration_spin.value()
            ),
            min_views=(
                self.min_views_spin.value()
            ),
            viral_score_min=(
                self.viral_min_spin.value()
            ),
            niche_score_min=(
                self.niche_min_spin.value()
            ),
            llm_candidate_limit=(
                self.llm_limit_spin.value()
            ),
            max_search_queries_per_run=(
                self.max_queries_spin.value()
            ),
        )

    def _save_current(
        self,
    ) -> bool:
        if not self._current_name:
            return False

        try:
            profile = self._profile_from_form()

            self.store.save(
                profile,
                original_name=self._current_name,
            )

        except Exception as exc:
            QMessageBox.critical(
                self,
                "No pude guardar el perfil",
                str(exc),
            )
            return False

        old_name = (
            self._current_name
        )
        new_name = (
            profile.name
        )

        self._current_name = (
            new_name
        )
        self.selected_profile_name = (
            new_name
        )
        self._dirty = False
        self.changed = True

        self.status_label.setText(
            f"✓ Perfil '{new_name}' guardado."
        )

        if old_name != new_name:
            self._reload_list(
                preferred=new_name
            )

        return True

    # -------------------------------------------------------------
    # CRUD
    # -------------------------------------------------------------
    def _new_profile(
        self,
    ) -> None:
        if not self._confirm_discard_or_save():
            return

        name, ok = QInputDialog.getText(
            self,
            "Nuevo perfil",
            "Nombre:",
        )

        if not ok:
            return

        name = name.strip()

        try:
            profile = (
                self.store.create_template(
                    name
                )
            )

            self.store.save(
                profile
            )

        except Exception as exc:
            QMessageBox.critical(
                self,
                "Nuevo perfil",
                str(exc),
            )
            return

        self.changed = True
        self._reload_list(
            preferred=profile.name
        )

    def _duplicate_profile(
        self,
    ) -> None:
        source = self._current_name

        if not source:
            return

        if not self._confirm_discard_or_save():
            return

        suggestion = (
            source
            + "_copy"
        )

        name, ok = QInputDialog.getText(
            self,
            "Duplicar perfil",
            "Nombre del duplicado:",
            text=suggestion,
        )

        if not ok:
            return

        try:
            profile = self.store.duplicate(
                source,
                name.strip(),
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Duplicar perfil",
                str(exc),
            )
            return

        self.changed = True
        self._reload_list(
            preferred=profile.name
        )

    def _delete_profile(
        self,
    ) -> None:
        name = self._current_name

        if not name:
            return

        names = self.store.list_names()

        if len(names) <= 1:
            QMessageBox.information(
                self,
                "Eliminar perfil",
                (
                    "Viral Radar necesita al menos "
                    "un perfil. Crea otro antes de "
                    "eliminar este."
                ),
            )
            return

        answer = QMessageBox.warning(
            self,
            "Eliminar perfil",
            (
                f"¿Eliminar '{name}'?\n\n"
                "Se borrará su YAML. Los videos, snapshots "
                "y análisis históricos de SQLite no se borran."
            ),
            (
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No
            ),
            QMessageBox.StandardButton.No,
        )

        if (
            answer
            != QMessageBox.StandardButton.Yes
        ):
            return

        try:
            self.store.delete(
                name
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Eliminar perfil",
                str(exc),
            )
            return

        self.changed = True
        self._current_name = None
        self._dirty = False

        remaining = (
            self.store.list_names()
        )

        self._reload_list(
            preferred=(
                remaining[0]
                if remaining
                else None
            )
        )

    # -------------------------------------------------------------
    # Dirty state
    # -------------------------------------------------------------
    def _mark_dirty(
        self,
        *args,
    ) -> None:
        del args

        if self._loading_form:
            return

        if self._current_name:
            self._dirty = True

            self.status_label.setText(
                "● Hay cambios sin guardar."
            )

    def _confirm_discard_or_save(
        self,
    ) -> bool:
        if not self._dirty:
            return True

        choice = QMessageBox.question(
            self,
            "Cambios sin guardar",
            (
                "Hay cambios sin guardar.\n\n"
                "¿Quieres guardarlos antes de continuar?"
            ),
            (
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel
            ),
            QMessageBox.StandardButton.Save,
        )

        if (
            choice
            == QMessageBox.StandardButton.Cancel
        ):
            return False

        if (
            choice
            == QMessageBox.StandardButton.Save
        ):
            return self._save_current()

        self._dirty = False
        return True

    def _clear_form(
        self,
    ) -> None:
        self._loading_form = True

        for widget in (
            self.name_edit,
            self.description_edit,
            self.search_queries_edit,
            self.topic_signals_edit,
            self.keywords_edit,
            self.exclude_edit,
            self.languages_edit,
            self.regions_edit,
        ):
            widget.clear()

        self._current_name = None
        self._dirty = False
        self._loading_form = False

    def closeEvent(
        self,
        event,
    ) -> None:
        if not self._confirm_discard_or_save():
            event.ignore()
            return

        self.selected_profile_name = (
            self._current_name
            or self.selected_profile_name
        )

        event.accept()
