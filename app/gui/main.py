from __future__ import annotations

import sys
from datetime import datetime, timedelta

from PySide6.QtCore import QByteArray, Qt, QThread, QTimer, QUrl, Slot
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ai.factory import ai_provider_display_name
from app.ai.llama_runtime import stop_global_runtime
from app.config import SettingsStore
from app.gui.backend import analyze_cache, refresh_discovery, update_metrics
from app.gui.detail import VideoDetailDialog, load_video_history
from app.gui.diagnostics_dialog import DiagnosticsDialog
from app.gui.settings_dialog import SettingsDialog
from app.gui.profiles_dialog import ProfilesDialog
from app.gui.worker import AsyncWorker
from app.diagnostics import configure_logging
from app.errors import friendly_error_from_traceback
from app.paths import ensure_user_layout
from app.gui.onboarding_dialog import OnboardingDialog
from app.profiles.loader import list_profiles
from app.scoring.opportunity import calculate_opportunity_score


def _state_label(state: str) -> str:
    return {
        "rising": "🚀 Rising",
        "stable": "→ Stable",
        "slowing": "↓ Slowing",
        "warming_up": "… Warm-up",
    }.get(state, state)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self._settings_store = SettingsStore()
        self._preferences = (
            self._settings_store.load_preferences()
        )

        self.setWindowTitle("Viral Radar")
        self.resize(1580, 930)

        self._thread: QThread | None = None
        self._worker: AsyncWorker | None = None
        self._active_job_kind: str | None = None
        self._active_job_profile: str | None = None

        # V0.8.1: contexto del trabajo activo.
        # Se usa para que las señales del worker lleguen directamente
        # a Slots del MainWindow, que siempre vive en el GUI thread.
        self._active_success_message: str = ""
        self._active_result_handler = None
        self._active_error_handler = None
        self._active_before_snapshot: dict = {}

        self._all_results = []
        self._visible_results = []

        # V0.8: memoria de la sesión. No se guarda en SQLite.
        self._session_history: list[dict] = []

        # V0.7 scheduler
        self._scheduler_due_at: datetime | None = None
        self._last_auto_at: datetime | None = None
        self._last_auto_error_at: datetime | None = None

        self._auto_timer = QTimer(self)
        self._auto_timer.setSingleShot(True)
        self._auto_timer.timeout.connect(self._scheduler_tick)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_scheduler_labels)
        self._clock_timer.start()

        self._build_ui()
        self._load_profiles()
        self._restore_persistent_state()
        self._update_ai_engine_label()
        self._update_scheduler_labels()

        QTimer.singleShot(
            0,
            self._maybe_show_onboarding,
        )

    def _maybe_show_onboarding(self) -> None:
        state = (
            self._settings_store
            .load_ui_state()
        )

        if state.get(
            "onboarding_v016_done"
        ):
            return

        # Existing installations that already have a persistent API key do
        # not need to see the new first-run wizard after an upgrade. A wizard
        # that was already started is different: it must resume even if step 1
        # saved the key before the user chose an AI option.
        if (
            self._settings_store.load_youtube_api_key()
            and not state.get(
                "onboarding_v016_started"
            )
        ):
            state[
                "onboarding_v016_done"
            ] = True

            self._settings_store.save_ui_state(
                state
            )
            return

        state[
            "onboarding_v016_started"
        ] = True
        self._settings_store.save_ui_state(
            state
        )

        dialog = OnboardingDialog(
            store=self._settings_store,
            initial_profile=self._selected_profile(),
            parent=self,
        )

        result = dialog.exec()

        # Closing "Salir por ahora" intentionally leaves onboarding pending,
        # so it appears again on the next launch.
        if (
            result
            != QDialog.DialogCode.Accepted
        ):
            return

        state = (
            self._settings_store
            .load_ui_state()
        )
        state[
            "onboarding_v016_done"
        ] = True
        state[
            "onboarding_v016_started"
        ] = False

        self._settings_store.save_ui_state(
            state
        )

        self._preferences = (
            self._settings_store
            .load_preferences()
        )

        use_ai = bool(
            self._settings_store
            .load_ui_state()
            .get(
                "use_ai",
                True,
            )
        )
        self.llm_checkbox.blockSignals(True)
        self.llm_checkbox.setChecked(
            use_ai
        )
        self.llm_checkbox.blockSignals(False)
        self.force_llm_checkbox.setEnabled(
            use_ai
        )

        self._update_ai_engine_label()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title_row = QHBoxLayout()
        title_box = QVBoxLayout()

        title = QLabel("Viral Radar")
        title_font = QFont()
        title_font.setPointSize(20)
        title_font.setBold(True)
        title.setFont(title_font)

        subtitle = QLabel("Radar local de contenido viral · YouTube + IA local + SQLite")
        subtitle.setStyleSheet("color: #888;")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)

        self.settings_button = QPushButton("⚙ Configuración")
        self.settings_button.setMinimumHeight(34)
        self.settings_button.clicked.connect(self._open_settings)

        self.diagnostics_button = QPushButton("🩺 Diagnóstico")
        self.diagnostics_button.setMinimumHeight(34)
        self.diagnostics_button.clicked.connect(
            self._open_diagnostics
        )

        self.profiles_button = QPushButton("👥 Perfiles")
        self.profiles_button.setMinimumHeight(34)
        self.profiles_button.clicked.connect(
            self._open_profiles
        )

        self.history_toggle_button = QPushButton("Ocultar historial")
        self.history_toggle_button.setMinimumHeight(34)
        self.history_toggle_button.clicked.connect(self._toggle_history_panel)

        title_row.addLayout(title_box)
        title_row.addStretch(1)
        title_row.addWidget(self.profiles_button, alignment=Qt.AlignmentFlag.AlignTop)
        title_row.addWidget(self.diagnostics_button, alignment=Qt.AlignmentFlag.AlignTop)
        title_row.addWidget(self.settings_button, alignment=Qt.AlignmentFlag.AlignTop)
        title_row.addWidget(self.history_toggle_button, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(title_row)

        controls = QFrame()
        controls.setFrameShape(QFrame.Shape.StyledPanel)
        controls_layout = QHBoxLayout(controls)

        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(180)
        self.llm_checkbox = QCheckBox("Usar IA")
        self.llm_checkbox.setChecked(True)

        self.force_llm_checkbox = QCheckBox("Forzar reanálisis")
        self.force_llm_checkbox.setChecked(False)
        self.force_llm_checkbox.setToolTip(
            "Ignora el caché semántico y vuelve a enviar "
            "los candidatos al motor de IA."
        )
        self.llm_checkbox.toggled.connect(
            self.force_llm_checkbox.setEnabled
        )

        self.limit_spin = QSpinBox()
        self.limit_spin.setRange(5, 100)
        self.limit_spin.setValue(30)

        self.metrics_limit_spin = QSpinBox()
        self.metrics_limit_spin.setRange(10, 500)
        self.metrics_limit_spin.setValue(100)

        controls_layout.addWidget(QLabel("Perfil:"))
        controls_layout.addWidget(self.profile_combo)
        controls_layout.addSpacing(8)
        controls_layout.addWidget(self.llm_checkbox)
        controls_layout.addWidget(self.force_llm_checkbox)

        self.ai_engine_label = QLabel("Motor IA: —")
        self.ai_engine_label.setStyleSheet("color: #777;")
        controls_layout.addWidget(self.ai_engine_label)
        controls_layout.addSpacing(8)
        controls_layout.addWidget(QLabel("Resultados:"))
        controls_layout.addWidget(self.limit_spin)
        controls_layout.addSpacing(8)
        controls_layout.addWidget(QLabel("Seguimiento:"))
        controls_layout.addWidget(self.metrics_limit_spin)
        controls_layout.addStretch(1)
        layout.addWidget(controls)

        actions = QHBoxLayout()
        self.cache_button = QPushButton("🔎 Analizar caché")
        self.metrics_button = QPushButton("📊 Actualizar métricas")
        self.refresh_button = QPushButton("⚠ Descubrir contenido nuevo")

        for button in (self.cache_button, self.metrics_button, self.refresh_button):
            button.setMinimumHeight(42)

        self.cache_button.clicked.connect(self._analyze_cache)
        self.metrics_button.clicked.connect(self._update_metrics)
        self.refresh_button.clicked.connect(self._refresh_discovery)

        actions.addWidget(self.cache_button)
        actions.addWidget(self.metrics_button)
        actions.addWidget(self.refresh_button)
        actions.addStretch(1)
        layout.addLayout(actions)

        warning = QLabel(
            "⚠ Descubrir contenido nuevo consume cuota de search.list. "
            "Analizar caché y actualizar métricas no hacen descubrimiento nuevo."
        )
        warning.setWordWrap(True)
        warning.setStyleSheet("color: #b8860b;")
        layout.addWidget(warning)

        # Scheduler
        scheduler = QFrame()
        scheduler.setFrameShape(QFrame.Shape.StyledPanel)
        scheduler_layout = QVBoxLayout(scheduler)
        scheduler_layout.setContentsMargins(12, 10, 12, 10)
        scheduler_layout.setSpacing(8)

        scheduler_top = QHBoxLayout()
        scheduler_title = QLabel("Seguimiento automático")
        f = QFont()
        f.setBold(True)
        scheduler_title.setFont(f)

        self.scheduler_checkbox = QCheckBox("Activar actualizaciones automáticas")
        self.scheduler_interval_spin = QSpinBox()
        self.scheduler_interval_spin.setRange(30, 360)
        self.scheduler_interval_spin.setSingleStep(15)
        self.scheduler_interval_spin.setValue(60)
        self.scheduler_interval_spin.setSuffix(" min")
        self.scheduler_state_label = QLabel("● Inactivo")
        self.scheduler_state_label.setStyleSheet("color: #777;")

        scheduler_top.addWidget(scheduler_title)
        scheduler_top.addSpacing(12)
        scheduler_top.addWidget(self.scheduler_checkbox)
        scheduler_top.addSpacing(8)
        scheduler_top.addWidget(QLabel("Cada:"))
        scheduler_top.addWidget(self.scheduler_interval_spin)
        scheduler_top.addSpacing(12)
        scheduler_top.addWidget(self.scheduler_state_label)
        scheduler_top.addStretch(1)

        scheduler_bottom = QHBoxLayout()
        self.scheduler_next_label = QLabel("Próxima: —")
        self.scheduler_last_label = QLabel("Última automática: —")
        scheduler_note = QLabel("Solo actualiza métricas conocidas · No usa IA · No usa search.list")
        scheduler_note.setStyleSheet("color: #777;")

        scheduler_bottom.addWidget(self.scheduler_next_label)
        scheduler_bottom.addSpacing(18)
        scheduler_bottom.addWidget(self.scheduler_last_label)
        scheduler_bottom.addStretch(1)
        scheduler_bottom.addWidget(scheduler_note)

        scheduler_layout.addLayout(scheduler_top)
        scheduler_layout.addLayout(scheduler_bottom)

        self.scheduler_checkbox.toggled.connect(self._scheduler_toggled)
        self.scheduler_interval_spin.valueChanged.connect(self._scheduler_interval_changed)
        layout.addWidget(scheduler)

        # Filtros
        filters = QFrame()
        filters.setFrameShape(QFrame.Shape.StyledPanel)
        filters_layout = QHBoxLayout(filters)
        filters_layout.setContentsMargins(12, 10, 12, 10)
        filters_layout.setSpacing(10)

        filters_title = QLabel("Filtros:")
        ff = QFont()
        ff.setBold(True)
        filters_title.setFont(ff)

        self.search_filter = QLineEdit()
        self.search_filter.setPlaceholderText("Buscar título o canal...")
        self.search_filter.setClearButtonEnabled(True)
        self.search_filter.setMinimumWidth(220)

        self.state_filter = QComboBox()
        self.state_filter.addItem("Todos los estados", None)
        self.state_filter.addItem("🚀 Rising", "rising")
        self.state_filter.addItem("→ Stable", "stable")
        self.state_filter.addItem("↓ Slowing", "slowing")
        self.state_filter.addItem("… Warm-up", "warming_up")

        self.min_viral_spin = QSpinBox()
        self.min_viral_spin.setRange(0, 100)
        self.min_niche_spin = QSpinBox()
        self.min_niche_spin.setRange(0, 100)
        self.min_opportunity_spin = QSpinBox()
        self.min_opportunity_spin.setRange(0, 100)

        self.reset_filters_button = QPushButton("Limpiar filtros")
        self.reset_filters_button.clicked.connect(self._reset_filters)

        filters_layout.addWidget(filters_title)
        filters_layout.addWidget(self.search_filter)
        filters_layout.addSpacing(4)
        filters_layout.addWidget(QLabel("Estado:"))
        filters_layout.addWidget(self.state_filter)
        filters_layout.addSpacing(4)
        filters_layout.addWidget(QLabel("Viral ≥"))
        filters_layout.addWidget(self.min_viral_spin)
        filters_layout.addSpacing(4)
        filters_layout.addWidget(QLabel("Nicho ≥"))
        filters_layout.addWidget(self.min_niche_spin)
        filters_layout.addSpacing(4)
        filters_layout.addWidget(QLabel("Oportunidad ≥"))
        filters_layout.addWidget(self.min_opportunity_spin)
        filters_layout.addSpacing(6)
        filters_layout.addWidget(self.reset_filters_button)
        filters_layout.addStretch(1)
        layout.addWidget(filters)

        self.search_filter.textChanged.connect(self._apply_filters)
        self.state_filter.currentIndexChanged.connect(self._apply_filters)
        self.min_viral_spin.valueChanged.connect(self._apply_filters)
        self.min_niche_spin.valueChanged.connect(self._apply_filters)
        self.min_opportunity_spin.valueChanged.connect(self._apply_filters)

        # Estado
        status_row = QHBoxLayout()
        self.status_label = QLabel("Listo.")
        self.status_label.setStyleSheet("color: #777;")
        self.result_count_label = QLabel("0 resultados")
        self.result_count_label.setStyleSheet("color: #777;")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(220)
        self.progress.hide()

        status_row.addWidget(self.status_label)
        status_row.addSpacing(12)
        status_row.addWidget(self.result_count_label)
        status_row.addStretch(1)
        status_row.addWidget(self.progress)
        layout.addLayout(status_row)

        # Tabla + historial lateral
        self.content_splitter = QSplitter(Qt.Orientation.Horizontal)

        self.table = QTableWidget()
        self.table.setColumnCount(13)
        self.table.setHorizontalHeaderLabels([
            "#", "Base", "Viral", "Real v/h", "Accel", "Conf", "Estado",
            "Nicho", "Oportunidad", "Views", "Prom v/h", "Canal", "Título",
        ])
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(12, QHeaderView.ResizeMode.Stretch)
        self.table.cellDoubleClicked.connect(self._open_video_detail)

        self.content_splitter.addWidget(self.table)
        self.history_panel = self._build_history_panel()
        self.content_splitter.addWidget(self.history_panel)
        self.content_splitter.setStretchFactor(0, 1)
        self.content_splitter.setStretchFactor(1, 0)
        self.content_splitter.setSizes([1180, 360])
        layout.addWidget(self.content_splitter, 1)

        footer = QLabel(
            "Tip: doble clic en una fila para abrir la ficha del video. "
            "Desde allí puedes abrir YouTube y ver su evolución histórica."
        )
        footer.setStyleSheet("color: #777;")
        layout.addWidget(footer)

    def _build_history_panel(self) -> QWidget:
        panel = QFrame()
        panel.setFrameShape(QFrame.Shape.StyledPanel)
        panel.setMinimumWidth(320)
        panel.setMaximumWidth(460)

        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(12, 12, 12, 12)
        panel_layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Historial de sesión")
        f = QFont()
        f.setPointSize(12)
        f.setBold(True)
        title.setFont(f)

        self.clear_history_button = QPushButton("Limpiar")
        self.clear_history_button.clicked.connect(self._clear_history)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.clear_history_button)
        panel_layout.addLayout(header)

        note = QLabel(
            "Se borra al cerrar Viral Radar. Los snapshots históricos reales siguen en SQLite."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #777;")
        panel_layout.addWidget(note)

        self.history_scroll = QScrollArea()
        self.history_scroll.setWidgetResizable(True)
        self.history_scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.history_content = QWidget()
        self.history_cards_layout = QVBoxLayout(self.history_content)
        self.history_cards_layout.setContentsMargins(0, 0, 0, 0)
        self.history_cards_layout.setSpacing(8)

        self.history_empty_label = QLabel("Todavía no hay actividad en esta sesión.")
        self.history_empty_label.setWordWrap(True)
        self.history_empty_label.setStyleSheet("color: #888; padding: 10px 2px;")
        self.history_cards_layout.addWidget(self.history_empty_label)
        self.history_cards_layout.addStretch(1)

        self.history_scroll.setWidget(self.history_content)
        panel_layout.addWidget(self.history_scroll, 1)
        return panel

    # ------------------------------------------------------------------
    # Historial de sesión
    # ------------------------------------------------------------------
    def _toggle_history_panel(self) -> None:
        was_visible = self.history_panel.isVisible()
        self.history_panel.setVisible(not was_visible)
        self.history_toggle_button.setText(
            "Mostrar historial" if was_visible else "Ocultar historial"
        )
        if not was_visible:
            width = max(self.content_splitter.width(), 1000)
            self.content_splitter.setSizes([max(width - 360, 600), 360])

    def _clear_history(self) -> None:
        self._session_history.clear()

        # El último item es el stretch.
        while self.history_cards_layout.count() > 1:
            item = self.history_cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        self.history_empty_label = QLabel("Todavía no hay actividad en esta sesión.")
        self.history_empty_label.setWordWrap(True)
        self.history_empty_label.setStyleSheet("color: #888; padding: 10px 2px;")
        self.history_cards_layout.insertWidget(0, self.history_empty_label)

    def _capture_result_snapshot(self, results) -> dict:
        snapshot = {}
        for result in results or []:
            trend = result.trend
            snapshot[result.item.external_id] = {
                "title": result.item.title,
                "channel": result.item.channel_title,
                "views": result.item.views,
                "viral": result.effective_viral_score,
                "real_vh": trend.real_views_per_hour if trend else None,
                "state": trend.state if trend else "warming_up",
                "niche": result.relevance.niche_score if result.relevance else None,
                "opportunity": result.opportunity_score,
            }
        return snapshot

    def _history_job_title(self, job_kind: str) -> tuple[str, str]:
        return {
            "cache_llm": ("🧠", "Caché + IA"),
            "cache_plain": ("🔎", "Caché sin IA"),
            "manual_metrics": ("📊", "Actualización manual"),
            "auto_metrics": ("⏱", "Actualización automática"),
            "refresh_llm": ("🌐", "Descubrimiento + IA"),
            "refresh_plain": ("🌐", "Descubrimiento sin IA"),
        }.get(job_kind, ("•", "Operación"))

    def _build_history_summary(self, job_kind: str, results, before: dict) -> list[str]:
        after = self._capture_result_snapshot(results)
        lines: list[str] = []

        if job_kind in ("manual_metrics", "auto_metrics"):
            lines.append(f"{len(after)} videos seguidos")
            common_ids = set(before) & set(after)

            if not common_ids:
                lines.append("Sin filas comparables en la vista anterior.")
                return lines

            total_gain = 0
            transitions = {"rising": 0, "stable": 0, "slowing": 0, "warming_up": 0}
            top_id = None
            top_gain = -1

            for video_id in common_ids:
                old = before[video_id]
                new = after[video_id]
                gain = max(0, new["views"] - old["views"])
                total_gain += gain

                if new["state"] != old["state"]:
                    transitions[new["state"]] = transitions.get(new["state"], 0) + 1

                if gain > top_gain:
                    top_gain = gain
                    top_id = video_id

            lines.append(f"+{total_gain:,} views en {len(common_ids)} comparables")

            changed = []
            if transitions["rising"]:
                changed.append(f"🚀 {transitions['rising']} Rising")
            if transitions["stable"]:
                changed.append(f"→ {transitions['stable']} Stable")
            if transitions["slowing"]:
                changed.append(f"↓ {transitions['slowing']} Slowing")
            if changed:
                lines.append("Cambios: " + " · ".join(changed))

            if top_id is not None and top_gain > 0:
                old = before[top_id]
                new = after[top_id]
                title = new["title"]
                if len(title) > 42:
                    title = title[:39] + "..."
                lines.append(f"Mayor subida: {title}")
                lines.append(
                    f"{old['views']:,} → {new['views']:,} views (+{top_gain:,})"
                )
                if old["real_vh"] is not None and new["real_vh"] is not None:
                    lines.append(
                        f"Real v/h: {old['real_vh']:,.0f} → {new['real_vh']:,.0f}"
                    )
                lines.append(f"Viral: {old['viral']:.1f} → {new['viral']:.1f}")

            return lines

        if job_kind in ("cache_llm", "cache_plain"):
            lines.append(f"{len(after)} resultados")
            if job_kind == "cache_llm":
                cache_hits = sum(
                    1
                    for result in results or []
                    if getattr(
                        result,
                        "relevance_source",
                        None,
                    ) == "cache"
                )
                new_calls = sum(
                    1
                    for result in results or []
                    if getattr(
                        result,
                        "relevance_source",
                        None,
                    ) in ("ollama", "embedded")
                )

                if cache_hits or new_calls:
                    lines.append(
                        f"Visibles: {cache_hits} reutilizados · "
                        f"{new_calls} nuevos con IA"
                    )

                scored = [x for x in after.values() if x["opportunity"] is not None]
                if scored:
                    best = max(scored, key=lambda x: x["opportunity"])
                    title = best["title"]
                    if len(title) > 42:
                        title = title[:39] + "..."
                    lines.append(f"Mejor oportunidad: {best['opportunity']:.1f}")
                    lines.append(title)
            return lines

        if job_kind in ("refresh_llm", "refresh_plain"):
            lines.append(f"{len(after)} candidatos mostrados")

            if job_kind == "refresh_llm":
                cache_hits = sum(
                    1
                    for result in results or []
                    if getattr(
                        result,
                        "relevance_source",
                        None,
                    ) == "cache"
                )
                new_calls = sum(
                    1
                    for result in results or []
                    if getattr(
                        result,
                        "relevance_source",
                        None,
                    ) in ("ollama", "embedded")
                )

                lines.append(
                    f"Visibles: {cache_hits} reutilizados · "
                    f"{new_calls} nuevos con IA"
                )
            else:
                lines.append(
                    "Sin clasificación semántica."
                )

            return lines

        lines.append(f"{len(after)} resultados")
        return lines

    def _add_history_entry(
        self,
        *,
        job_kind: str,
        lines: list[str],
        profile: str | None,
        is_error: bool = False,
    ) -> None:
        now = datetime.now()
        icon, title = self._history_job_title(job_kind)
        self._session_history.insert(0, {
            "time": now,
            "job_kind": job_kind,
            "title": title,
            "lines": list(lines),
            "profile": profile,
            "is_error": is_error,
        })

        self.history_empty_label.hide()

        card = QFrame()
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 9, 10, 9)
        card_layout.setSpacing(4)

        top = QHBoxLayout()
        title_label = QLabel(f"{icon} {title}")
        f = QFont()
        f.setBold(True)
        title_label.setFont(f)
        time_label = QLabel(now.strftime("%H:%M:%S"))
        time_label.setStyleSheet("color: #777;")
        top.addWidget(title_label)
        top.addStretch(1)
        top.addWidget(time_label)
        card_layout.addLayout(top)

        if profile:
            p = QLabel(f"Perfil: {profile}")
            p.setStyleSheet("color: #777;")
            card_layout.addWidget(p)

        for index, line in enumerate(lines):
            label = QLabel(line)
            label.setWordWrap(True)
            if is_error:
                label.setStyleSheet("color: #b22222;")
            elif index > 0:
                label.setStyleSheet("color: #666;")
            card_layout.addWidget(label)

        self.history_cards_layout.insertWidget(0, card)

    def _record_success_history(
        self,
        job_kind: str,
        results,
        before: dict,
        profile: str | None,
    ) -> None:
        self._add_history_entry(
            job_kind=job_kind,
            lines=self._build_history_summary(job_kind, results, before),
            profile=profile,
        )

    def _record_error_history(
        self,
        job_kind: str,
        traceback_text: str,
        profile: str | None,
    ) -> None:
        last_line = (
            traceback_text.strip().splitlines()[-1]
            if traceback_text.strip()
            else "Error desconocido"
        )
        self._add_history_entry(
            job_kind=job_kind,
            lines=["Error durante la operación.", last_line],
            profile=profile,
            is_error=True,
        )


    # ------------------------------------------------------------------
    # V0.11 · Configuración persistente
    # ------------------------------------------------------------------
    def _update_ai_engine_label(self) -> None:
        self._preferences = (
            self._settings_store.load_preferences()
        )

        self.ai_engine_label.setText(
            "Motor IA: "
            + ai_provider_display_name(
                self._preferences.ai_provider
            )
        )

    def _open_profiles(self) -> None:
        if self._thread_is_running():
            QMessageBox.information(
                self,
                "Perfiles",
                "Espera a que termine la operación actual.",
            )
            return

        # El QDialog modal sigue procesando timers de Qt.
        # Pausamos el scheduler para que no arranque un update
        # mientras se edita/renombra/elimina un perfil.
        scheduler_was_enabled = (
            self.scheduler_checkbox.isChecked()
        )

        if scheduler_was_enabled:
            self._auto_timer.stop()
            self._scheduler_due_at = None
            self._update_scheduler_labels()

        current = self._selected_profile()

        dialog = ProfilesDialog(
            selected_profile=current,
            parent=self,
        )
        dialog.exec()

        preferred = (
            dialog.selected_profile_name
            or current
        )

        self._load_profiles(
            preferred=preferred
        )

        self._save_persistent_state()

        if scheduler_was_enabled:
            self._schedule_next_auto()

        if dialog.changed:
            self.status_label.setText(
                "Perfiles actualizados. Los próximos análisis "
                "usarán la nueva configuración."
            )

    def _open_diagnostics(self) -> None:
        if self._thread_is_running():
            QMessageBox.information(
                self,
                "Diagnóstico",
                "Espera a que termine la operación actual.",
            )
            return

        dialog = DiagnosticsDialog(
            parent=self,
        )
        dialog.exec()

    def _open_settings(self) -> None:
        if self._thread_is_running():
            QMessageBox.information(
                self,
                "Configuración",
                "Espera a que termine la operación actual.",
            )
            return

        dialog = SettingsDialog(
            store=self._settings_store,
            parent=self,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._preferences = (
                self._settings_store.load_preferences()
            )
            self._update_ai_engine_label()
            self.status_label.setText(
                "Configuración guardada. Los próximos análisis usarán esos ajustes."
            )

    def _restore_persistent_state(self) -> None:
        state = self._settings_store.load_ui_state()

        # Perfil
        profiles = [
            self.profile_combo.itemText(index)
            for index in range(
                self.profile_combo.count()
            )
        ]

        wanted_profile = str(
            state.get(
                "profile",
                "programming",
            )
        )

        if wanted_profile in profiles:
            self.profile_combo.setCurrentText(
                wanted_profile
            )
        elif "programming" in profiles:
            self.profile_combo.setCurrentText(
                "programming"
            )
        elif profiles:
            self.profile_combo.setCurrentIndex(0)

        # Controles básicos. Forzar reanálisis NO se restaura.
        self.llm_checkbox.blockSignals(True)
        use_ai = bool(
            state.get("use_ai", True)
        )
        self.llm_checkbox.setChecked(
            use_ai
        )
        self.llm_checkbox.blockSignals(False)
        self.force_llm_checkbox.setChecked(False)
        self.force_llm_checkbox.setEnabled(
            use_ai
        )

        self.limit_spin.setValue(
            max(
                self.limit_spin.minimum(),
                min(
                    self.limit_spin.maximum(),
                    int(
                        state.get(
                            "result_limit",
                            30,
                        )
                    ),
                ),
            )
        )

        self.metrics_limit_spin.setValue(
            max(
                self.metrics_limit_spin.minimum(),
                min(
                    self.metrics_limit_spin.maximum(),
                    int(
                        state.get(
                            "tracking_limit",
                            100,
                        )
                    ),
                ),
            )
        )

        # Scheduler
        self.scheduler_interval_spin.blockSignals(True)
        self.scheduler_interval_spin.setValue(
            max(
                self.scheduler_interval_spin.minimum(),
                min(
                    self.scheduler_interval_spin.maximum(),
                    int(
                        state.get(
                            "scheduler_interval",
                            60,
                        )
                    ),
                ),
            )
        )
        self.scheduler_interval_spin.blockSignals(False)

        scheduler_enabled = bool(
            state.get(
                "scheduler_enabled",
                False,
            )
        )
        self.scheduler_checkbox.blockSignals(True)
        self.scheduler_checkbox.setChecked(
            scheduler_enabled
        )
        self.scheduler_checkbox.blockSignals(False)

        # Filtros
        filter_widgets = (
            self.search_filter,
            self.state_filter,
            self.min_viral_spin,
            self.min_niche_spin,
            self.min_opportunity_spin,
        )

        for widget in filter_widgets:
            widget.blockSignals(True)

        if self._preferences.remember_filters:
            filters = state.get(
                "filters",
                {},
            )
            if not isinstance(filters, dict):
                filters = {}

            self.search_filter.setText(
                str(
                    filters.get(
                        "search",
                        "",
                    )
                )
            )

            wanted_state = filters.get(
                "state"
            )
            state_index = self.state_filter.findData(
                wanted_state
            )
            self.state_filter.setCurrentIndex(
                state_index
                if state_index >= 0
                else 0
            )

            self.min_viral_spin.setValue(
                int(
                    filters.get(
                        "min_viral",
                        0,
                    )
                )
            )
            self.min_niche_spin.setValue(
                int(
                    filters.get(
                        "min_niche",
                        0,
                    )
                )
            )
            self.min_opportunity_spin.setValue(
                int(
                    filters.get(
                        "min_opportunity",
                        0,
                    )
                )
            )
        else:
            self.search_filter.clear()
            self.state_filter.setCurrentIndex(0)
            self.min_viral_spin.setValue(0)
            self.min_niche_spin.setValue(0)
            self.min_opportunity_spin.setValue(0)

        for widget in filter_widgets:
            widget.blockSignals(False)

        # Geometría / panel lateral
        geometry = state.get(
            "window_geometry"
        )
        if isinstance(geometry, str) and geometry:
            try:
                self.restoreGeometry(
                    QByteArray.fromBase64(
                        geometry.encode("ascii")
                    )
                )
            except Exception:
                pass

        splitter = state.get(
            "splitter_state"
        )
        if isinstance(splitter, str) and splitter:
            try:
                self.content_splitter.restoreState(
                    QByteArray.fromBase64(
                        splitter.encode("ascii")
                    )
                )
            except Exception:
                pass

        history_visible = bool(
            state.get(
                "history_visible",
                True,
            )
        )
        self.history_panel.setVisible(
            history_visible
        )
        self.history_toggle_button.setText(
            "Ocultar historial"
            if history_visible
            else "Mostrar historial"
        )

        self._apply_filters()

        if scheduler_enabled:
            self._schedule_next_auto()

    def _save_persistent_state(self) -> None:
        self._preferences = (
            self._settings_store.load_preferences()
        )

        filters = {}

        if self._preferences.remember_filters:
            filters = {
                "search": self.search_filter.text(),
                "state": self.state_filter.currentData(),
                "min_viral": self.min_viral_spin.value(),
                "min_niche": self.min_niche_spin.value(),
                "min_opportunity": self.min_opportunity_spin.value(),
            }

        state = {
            "profile": self._selected_profile(),
            "use_ai": self.llm_checkbox.isChecked(),
            "result_limit": self.limit_spin.value(),
            "tracking_limit": self.metrics_limit_spin.value(),
            "scheduler_enabled": self.scheduler_checkbox.isChecked(),
            "scheduler_interval": self.scheduler_interval_spin.value(),
            "filters": filters,
            "history_visible": self.history_panel.isVisible(),
            "window_geometry": bytes(
                self.saveGeometry().toBase64()
            ).decode("ascii"),
            "splitter_state": bytes(
                self.content_splitter.saveState().toBase64()
            ).decode("ascii"),
        }

        self._settings_store.save_ui_state(
            state
        )

    # ------------------------------------------------------------------
    # Perfiles / busy / threads
    # ------------------------------------------------------------------
    def _load_profiles(
        self,
        *,
        preferred: str | None = None,
    ) -> None:
        current = (
            preferred
            or self.profile_combo.currentText().strip()
            or None
        )

        self.profile_combo.blockSignals(
            True
        )
        self.profile_combo.clear()

        profiles = list_profiles()

        if not profiles:
            self.profile_combo.blockSignals(
                False
            )
            self.status_label.setText(
                "No se encontraron perfiles en ./profiles"
            )
            return

        self.profile_combo.addItems(
            profiles
        )

        if current in profiles:
            self.profile_combo.setCurrentText(
                current
            )
        elif "programming" in profiles:
            self.profile_combo.setCurrentText(
                "programming"
            )
        else:
            self.profile_combo.setCurrentIndex(
                0
            )

        self.profile_combo.blockSignals(
            False
        )

    def _selected_profile(self) -> str | None:
        value = self.profile_combo.currentText().strip()
        return value or None

    def _set_busy(self, busy: bool, message: str = "") -> None:
        for widget in (
            self.cache_button,
            self.metrics_button,
            self.refresh_button,
            self.settings_button,
            self.diagnostics_button,
            self.profiles_button,
            self.profile_combo,
            self.llm_checkbox,
            self.force_llm_checkbox,
            self.limit_spin,
            self.metrics_limit_spin,
        ):
            widget.setDisabled(busy)

        self.progress.setVisible(busy)
        if message:
            self.status_label.setText(message)

    def _clear_active_job_context(self) -> None:
        self._active_job_kind = None
        self._active_job_profile = None
        self._active_success_message = ""
        self._active_result_handler = None
        self._active_error_handler = None
        self._active_before_snapshot = {}

    def _thread_is_running(self) -> bool:
        if self._thread is None:
            return False

        try:
            return self._thread.isRunning()
        except RuntimeError:
            self._thread = None
            self._worker = None
            self._clear_active_job_context()
            return False

    @Slot(object)
    def _on_worker_success(self, results) -> None:
        """
        FIX V0.8.1

        Esta función pertenece al MainWindow, por lo que Qt la ejecuta
        en el hilo principal de la GUI. Aquí sí es seguro modificar
        tablas, labels, layouts y crear tarjetas del historial.
        """
        job_kind = self._active_job_kind or "manual"
        profile = self._active_job_profile
        before_snapshot = dict(self._active_before_snapshot)

        result_handler = (
            self._active_result_handler
            if self._active_result_handler is not None
            else self._show_results
        )

        result_handler(results)

        self._record_success_history(
            job_kind,
            results,
            before_snapshot,
            profile,
        )

        if self._active_success_message:
            self.status_label.setText(
                self._active_success_message
            )

    @Slot(str)
    def _on_worker_error(self, traceback_text: str) -> None:
        """
        Los errores también se procesan en el GUI thread.
        """
        job_kind = self._active_job_kind or "manual"
        profile = self._active_job_profile

        self._record_error_history(
            job_kind,
            traceback_text,
            profile,
        )

        error_handler = (
            self._active_error_handler
            if self._active_error_handler is not None
            else self._show_error
        )

        error_handler(traceback_text)

    @Slot()
    def _on_thread_finished(self) -> None:
        finished_kind = self._active_job_kind

        self._thread = None
        self._worker = None
        self._clear_active_job_context()

        self._set_busy(False)

        if (
            finished_kind == "auto_metrics"
            and self.scheduler_checkbox.isChecked()
        ):
            self._schedule_next_auto()

    def _run_async_job(
        self,
        fn,
        *args,
        loading_message: str,
        success_message: str,
        job_kind: str,
        result_handler=None,
        error_handler=None,
        **kwargs,
    ) -> None:
        if self._thread_is_running():
            return

        self._set_busy(True, loading_message)

        # Snapshot inmutable/primitivo del estado visual anterior.
        before_snapshot = self._capture_result_snapshot(
            self._all_results
        )

        profile = self._selected_profile()

        # Guardamos todo el contexto antes de arrancar el hilo.
        self._active_job_kind = job_kind
        self._active_job_profile = profile
        self._active_success_message = success_message
        self._active_result_handler = (
            result_handler
            if result_handler is not None
            else self._show_results
        )
        self._active_error_handler = (
            error_handler
            if error_handler is not None
            else self._show_error
        )
        self._active_before_snapshot = before_snapshot

        thread = QThread(self)
        worker = AsyncWorker(
            fn,
            *args,
            **kwargs,
        )

        worker.moveToThread(thread)
        thread.started.connect(worker.run)

        # CLAVE DEL FIX:
        # no conectamos a lambdas/funciones locales.
        # Conectamos directamente a Slots del MainWindow.
        worker.finished.connect(
            self._on_worker_success,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.failed.connect(
            self._on_worker_error,
            Qt.ConnectionType.QueuedConnection,
        )

        worker.done.connect(thread.quit)
        worker.done.connect(worker.deleteLater)

        thread.finished.connect(
            self._on_thread_finished,
            Qt.ConnectionType.QueuedConnection,
        )
        thread.finished.connect(thread.deleteLater)

        self._thread = thread
        self._worker = worker

        thread.start()

    # ------------------------------------------------------------------
    # Acciones manuales
    # ------------------------------------------------------------------
    def _analyze_cache(self) -> None:
        profile = self._selected_profile()
        if profile is None:
            return

        use_llm = self.llm_checkbox.isChecked()
        force_llm = (
            use_llm
            and self.force_llm_checkbox.isChecked()
        )

        suffix = (
            " + IA (forzado)"
            if force_llm
            else (
                " + IA"
                if use_llm
                else " sin LLM"
            )
        )

        self._run_async_job(
            analyze_cache,
            profile,
            limit=self.limit_spin.value(),
            use_llm=use_llm,
            force_llm=force_llm,
            loading_message=f"Analizando caché{suffix}...",
            success_message=f"Caché analizado{suffix}.",
            job_kind="cache_llm" if use_llm else "cache_plain",
        )

    def _update_metrics(self) -> None:
        profile = self._selected_profile()
        if profile is None:
            return

        self._run_async_job(
            update_metrics,
            profile,
            limit=self.metrics_limit_spin.value(),
            loading_message="Actualizando métricas de videos conocidos...",
            success_message="Métricas actualizadas.",
            job_kind="manual_metrics",
            result_handler=self._handle_manual_metrics_results,
        )

    def _refresh_discovery(self) -> None:
        profile = self._selected_profile()
        if profile is None:
            return

        use_llm = self.llm_checkbox.isChecked()
        force_llm = (
            use_llm
            and self.force_llm_checkbox.isChecked()
        )

        answer = QMessageBox.warning(
            self,
            "Consumir cuota de YouTube",
            (
                "Esta acción hará descubrimiento nuevo en YouTube y consumirá "
                "cuota de search.list.\n\n"
                f"Perfil: {profile}\n"
                f"Límite: {self.limit_spin.value()}\n"
                f"IA: {'Sí' if use_llm else 'No'}\n"
                f"Forzar reanálisis: {'Sí' if force_llm else 'No'}\n\n"
                "¿Continuar?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._run_async_job(
            refresh_discovery,
            profile,
            limit=self.limit_spin.value(),
            use_llm=use_llm,
            force_llm=force_llm,
            loading_message="Descubriendo contenido nuevo...",
            success_message="Descubrimiento completado y caché actualizado.",
            job_kind="refresh_llm" if use_llm else "refresh_plain",
        )

    # ------------------------------------------------------------------
    # Merge de métricas sin perder análisis de IA
    # ------------------------------------------------------------------
    def _merge_metrics_into_current(self, fresh_results) -> int:
        fresh_results = list(fresh_results or [])

        if not self._all_results:
            self._all_results = fresh_results
            self._apply_filters()
            return len(fresh_results)

        fresh_by_id = {
            result.item.external_id: result
            for result in fresh_results
        }

        updated = 0
        for existing in self._all_results:
            fresh = fresh_by_id.get(existing.item.external_id)
            if fresh is None:
                continue

            existing.item = fresh.item
            existing.viral = fresh.viral
            existing.live_viral_score = fresh.live_viral_score
            existing.trend = fresh.trend

            if existing.relevance is not None:
                existing.opportunity_score = calculate_opportunity_score(
                    existing.effective_viral_score,
                    existing.relevance.niche_score,
                )

            updated += 1

        self._apply_filters()
        return updated

    def _handle_manual_metrics_results(self, results) -> None:
        updated = self._merge_metrics_into_current(results)
        self.status_label.setText(
            "Métricas actualizadas · "
            f"{len(results or [])} seguidos · "
            f"{updated} filas actuales actualizadas."
        )

    # ------------------------------------------------------------------
    # Scheduler
    # ------------------------------------------------------------------
    def _scheduler_toggled(self, enabled: bool) -> None:
        if enabled:
            if self._selected_profile() is None:
                self.scheduler_checkbox.blockSignals(True)
                self.scheduler_checkbox.setChecked(False)
                self.scheduler_checkbox.blockSignals(False)
                QMessageBox.information(
                    self,
                    "Scheduler",
                    "No hay un perfil disponible para seguir.",
                )
                return

            self._schedule_next_auto()
            self.status_label.setText("Seguimiento automático activado.")
        else:
            self._auto_timer.stop()
            self._scheduler_due_at = None
            self.status_label.setText("Seguimiento automático desactivado.")

        self._update_scheduler_labels()

    def _scheduler_interval_changed(self, value: int) -> None:
        del value
        if self.scheduler_checkbox.isChecked():
            self._schedule_next_auto()

    def _schedule_next_auto(self) -> None:
        if not self.scheduler_checkbox.isChecked():
            return
        minutes = self.scheduler_interval_spin.value()
        self._scheduler_due_at = datetime.now() + timedelta(minutes=minutes)
        self._auto_timer.start(minutes * 60 * 1000)
        self._update_scheduler_labels()

    def _schedule_auto_retry(self, seconds: int = 60) -> None:
        if not self.scheduler_checkbox.isChecked():
            return
        self._scheduler_due_at = datetime.now() + timedelta(seconds=seconds)
        self._auto_timer.start(seconds * 1000)
        self._update_scheduler_labels()

    def _scheduler_tick(self) -> None:
        if not self.scheduler_checkbox.isChecked():
            return

        if self._thread_is_running():
            self.status_label.setText("Scheduler esperando a que termine la tarea actual...")
            self._schedule_auto_retry(60)
            return

        profile = self._selected_profile()
        if profile is None:
            self.status_label.setText("Scheduler: no hay perfil seleccionado.")
            self._schedule_auto_retry(60)
            return

        self._scheduler_due_at = None
        self._update_scheduler_labels()

        self._run_async_job(
            update_metrics,
            profile,
            limit=self.metrics_limit_spin.value(),
            loading_message="⏱ Actualización automática de métricas...",
            success_message="Actualización automática completada.",
            job_kind="auto_metrics",
            result_handler=self._handle_auto_metrics_results,
            error_handler=self._show_auto_error,
        )

    def _handle_auto_metrics_results(self, results) -> None:
        fresh_results = list(results or [])
        self._last_auto_at = datetime.now()
        self._last_auto_error_at = None
        updated = self._merge_metrics_into_current(fresh_results)
        self.status_label.setText(
            "Actualización automática completada · "
            f"{len(fresh_results)} seguidos · "
            f"{updated} filas actuales actualizadas."
        )
        self._update_scheduler_labels()

    def _show_auto_error(self, traceback_text: str) -> None:
        self._last_auto_error_at = datetime.now()

        _, friendly = (
            friendly_error_from_traceback(
                traceback_text
            )
        )

        self.status_label.setText(
            "Scheduler: "
            + friendly
        )

        self._update_scheduler_labels()

    def _update_scheduler_labels(self) -> None:
        if not hasattr(self, "scheduler_state_label"):
            return

        enabled = self.scheduler_checkbox.isChecked()
        if enabled:
            self.scheduler_state_label.setText("● Activo")
            self.scheduler_state_label.setStyleSheet("color: #2e8b57;")
        else:
            self.scheduler_state_label.setText("● Inactivo")
            self.scheduler_state_label.setStyleSheet("color: #777;")

        if enabled and self._scheduler_due_at is not None:
            remaining = max(
                0,
                int((self._scheduler_due_at - datetime.now()).total_seconds()),
            )
            minutes, seconds = divmod(remaining, 60)
            due_text = self._scheduler_due_at.strftime("%H:%M")
            self.scheduler_next_label.setText(
                f"Próxima: {due_text} (en {minutes}m {seconds:02d}s)"
            )
        elif enabled and self._active_job_kind == "auto_metrics":
            self.scheduler_next_label.setText("Próxima: calculando métricas...")
        else:
            self.scheduler_next_label.setText("Próxima: —")

        if self._last_auto_at is not None:
            self.scheduler_last_label.setText(
                "Última automática: " + self._last_auto_at.strftime("%H:%M:%S")
            )
        elif self._last_auto_error_at is not None:
            self.scheduler_last_label.setText(
                "Última automática: error "
                + self._last_auto_error_at.strftime("%H:%M:%S")
            )
        else:
            self.scheduler_last_label.setText("Última automática: —")

    # ------------------------------------------------------------------
    # Filtros
    # ------------------------------------------------------------------
    def _reset_filters(self) -> None:
        widgets = (
            self.search_filter,
            self.state_filter,
            self.min_viral_spin,
            self.min_niche_spin,
            self.min_opportunity_spin,
        )
        for widget in widgets:
            widget.blockSignals(True)

        self.search_filter.clear()
        self.state_filter.setCurrentIndex(0)
        self.min_viral_spin.setValue(0)
        self.min_niche_spin.setValue(0)
        self.min_opportunity_spin.setValue(0)

        for widget in widgets:
            widget.blockSignals(False)

        self._apply_filters()

    def _passes_filters(self, result) -> bool:
        search_text = self.search_filter.text().strip().lower()
        if search_text:
            haystack = f"{result.item.title} {result.item.channel_title}".lower()
            if search_text not in haystack:
                return False

        wanted_state = self.state_filter.currentData()
        if wanted_state is not None:
            actual_state = result.trend.state if result.trend else "warming_up"
            if actual_state != wanted_state:
                return False

        if result.effective_viral_score < self.min_viral_spin.value():
            return False

        min_niche = self.min_niche_spin.value()
        if min_niche > 0:
            niche = result.relevance.niche_score if result.relevance else None
            if niche is None or niche < min_niche:
                return False

        min_opportunity = self.min_opportunity_spin.value()
        if min_opportunity > 0:
            opportunity = result.opportunity_score
            if opportunity is None or opportunity < min_opportunity:
                return False

        return True

    def _apply_filters(self, *args) -> None:
        del args
        self._visible_results = [
            result
            for result in self._all_results
            if self._passes_filters(result)
        ]
        self._render_table(self._visible_results)

        total = len(self._all_results)
        visible = len(self._visible_results)
        self.result_count_label.setText(
            f"{visible} resultados"
            if total == visible
            else f"{visible} visibles / {total} totales"
        )

    # ------------------------------------------------------------------
    # Tabla / errores
    # ------------------------------------------------------------------
    def _show_error(self, traceback_text: str) -> None:
        title, friendly = (
            friendly_error_from_traceback(
                traceback_text
            )
        )

        self.status_label.setText(
            friendly
        )

        message = QMessageBox(
            self
        )
        message.setIcon(
            QMessageBox.Icon.Critical
        )
        message.setWindowTitle(
            title
        )
        message.setText(
            friendly
        )
        message.setInformativeText(
            "Puedes abrir 🩺 Diagnóstico para revisar "
            "YouTube, IA, SQLite y los logs."
        )
        message.setDetailedText(
            traceback_text
        )
        message.exec()

    def _numeric_item(
        self,
        display: str,
        value: float | int | None,
    ) -> QTableWidgetItem:
        item = QTableWidgetItem(display)
        if value is not None:
            item.setData(Qt.ItemDataRole.UserRole, float(value))
        item.setTextAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        return item

    def _show_results(self, results) -> None:
        self._all_results = list(results or [])
        self._apply_filters()
        if not self._all_results:
            self.status_label.setText("No hubo resultados.")

    def _render_table(self, results) -> None:
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(results))

        for row, result in enumerate(results):
            trend = result.trend
            base = result.viral.viral_score
            live = result.effective_viral_score
            real_vh = trend.real_views_per_hour if trend else None
            accel = trend.acceleration_pct if trend else None
            confidence = trend.confidence if trend else 0
            state = trend.state if trend else "warming_up"
            niche = result.relevance.niche_score if result.relevance else None
            opportunity = result.opportunity_score

            cells = [
                self._numeric_item(str(row + 1), row + 1),
                self._numeric_item(f"{base:.1f}", base),
                self._numeric_item(f"{live:.1f}", live),
                self._numeric_item(f"{real_vh:,.0f}" if real_vh is not None else "-", real_vh),
                self._numeric_item(f"{accel:+.0f}%" if accel is not None else "-", accel),
                self._numeric_item(f"{confidence * 100:.0f}%", confidence),
                QTableWidgetItem(_state_label(state)),
                self._numeric_item(str(niche) if niche is not None else "-", niche),
                self._numeric_item(
                    f"{opportunity:.1f}" if opportunity is not None else "-",
                    opportunity,
                ),
                self._numeric_item(f"{result.item.views:,}", result.item.views),
                self._numeric_item(
                    f"{result.item.views_per_hour:,.0f}",
                    result.item.views_per_hour,
                ),
                QTableWidgetItem(result.item.channel_title),
                QTableWidgetItem(result.item.title),
            ]

            for column, item in enumerate(cells):
                self.table.setItem(row, column, item)

            first_item = self.table.item(row, 0)

            # Datos necesarios para abrir la ficha incluso si el usuario
            # ordenó la tabla por otra columna.
            first_item.setData(
                Qt.ItemDataRole.UserRole + 1,
                result.item.url,
            )
            first_item.setData(
                Qt.ItemDataRole.UserRole + 2,
                result.item.external_id,
            )
            first_item.setData(
                Qt.ItemDataRole.UserRole + 3,
                result.item.platform,
            )

        self.table.setSortingEnabled(True)

    def _open_video_detail(self, row: int, column: int) -> None:
        del column

        first = self.table.item(row, 0)
        if first is None:
            return

        external_id = first.data(
            Qt.ItemDataRole.UserRole + 2
        )
        platform = first.data(
            Qt.ItemDataRole.UserRole + 3
        )

        if not external_id or not platform:
            return

        result = next(
            (
                candidate
                for candidate in self._all_results
                if (
                    candidate.item.external_id == external_id
                    and candidate.item.platform == platform
                )
            ),
            None,
        )

        if result is None:
            QMessageBox.warning(
                self,
                "Detalle del video",
                "No pude encontrar el resultado seleccionado en memoria.",
            )
            return

        try:
            snapshots = load_video_history(
                platform,
                external_id,
                limit=500,
            )
        except Exception as exc:
            message = QMessageBox(self)
            message.setIcon(
                QMessageBox.Icon.Critical
            )
            message.setWindowTitle(
                "Historial del video"
            )
            message.setText(
                "No pude leer los snapshots de SQLite."
            )
            message.setDetailedText(
                repr(exc)
            )
            message.exec()
            return

        dialog = VideoDetailDialog(
            result=result,
            snapshots=snapshots,
            parent=self,
        )
        dialog.exec()

    def closeEvent(self, event) -> None:
        if self._thread_is_running():
            QMessageBox.information(
                self,
                "Viral Radar",
                "Hay una operación en curso.\n\nEspera a que termine antes de cerrar la aplicación.",
            )
            event.ignore()
            return

        try:
            self._save_persistent_state()
        except Exception as exc:
            QMessageBox.warning(
                self,
                "Preferencias",
                "No pude guardar todas las preferencias de la interfaz.\n\n"
                + str(exc),
            )

        self._auto_timer.stop()
        self._clock_timer.stop()

        # Cierra el llama-server privado si estaba cargado.
        stop_global_runtime()

        event.accept()


def main() -> int:
    ensure_user_layout(
        migrate_development=True
    )
    configure_logging()

    app = QApplication(sys.argv)
    app.setApplicationName("Viral Radar")
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
