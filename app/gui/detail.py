from __future__ import annotations

from datetime import datetime
from typing import Callable

from PySide6.QtCore import Qt, QRectF, QUrl
from PySide6.QtGui import (
    QDesktopServices,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QHeaderView,
)

from app.config import Settings
from app.domain.models import MetricSnapshot
from app.scoring.live import calculate_live_viral_score
from app.scoring.trend import calculate_trend_metrics
from app.storage.sqlite import SQLiteRepository


def load_video_history(
    platform: str,
    external_id: str,
    *,
    limit: int = 500,
) -> list[MetricSnapshot]:
    """
    Lee únicamente SQLite. No usa YouTube ni Ollama.
    get_recent_snapshots devuelve: más reciente -> más antiguo.
    """
    settings = Settings.from_env()
    repository = SQLiteRepository(
        settings.db_path
    )

    try:
        return repository.get_recent_snapshots(
            platform,
            external_id,
            limit=max(
                1,
                min(
                    limit,
                    5000,
                ),
            ),
        )
    finally:
        repository.close()


def _compact_number(
    value: float,
) -> str:
    absolute = abs(value)

    if absolute >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"

    if absolute >= 1_000:
        return f"{value / 1_000:.1f}K"

    if absolute >= 100:
        return f"{value:,.0f}"

    return f"{value:.1f}"


def _state_label(
    state: str,
) -> str:
    return {
        "rising": "🚀 Rising",
        "stable": "→ Stable",
        "slowing": "↓ Slowing",
        "warming_up": "… Warm-up",
    }.get(
        state,
        state,
    )


class LineHistoryChart(QWidget):
    """
    Gráfico liviano hecho con QPainter.
    No agrega dependencias nuevas.
    """

    def __init__(
        self,
        title: str,
        *,
        value_formatter: Callable[[float], str] | None = None,
        parent=None,
    ):
        super().__init__(parent)

        self.title = title
        self.value_formatter = (
            value_formatter
            or _compact_number
        )

        self._points: list[
            tuple[
                datetime,
                float | None,
            ]
        ] = []

        self.setMinimumHeight(205)

    def set_points(
        self,
        points: list[
            tuple[
                datetime,
                float | None,
            ]
        ],
    ) -> None:
        self._points = list(
            points
        )
        self.update()

    def paintEvent(
        self,
        event,
    ) -> None:
        del event

        painter = QPainter(self)
        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )

        palette = self.palette()
        text_color = palette.text().color()
        muted_color = palette.mid().color()
        grid_color = palette.midlight().color()
        line_color = palette.highlight().color()

        painter.setPen(
            text_color
        )

        title_font = QFont(
            painter.font()
        )
        title_font.setBold(True)
        painter.setFont(
            title_font
        )

        painter.drawText(
            12,
            20,
            self.title,
        )

        valid = [
            (timestamp, value)
            for timestamp, value
            in self._points
            if value is not None
        ]

        if len(valid) < 2:
            painter.setPen(
                muted_color
            )
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                (
                    "Se necesitan al menos "
                    "2 puntos para graficar."
                ),
            )
            return

        left = 62.0
        right = 16.0
        top = 34.0
        bottom = 34.0

        chart = QRectF(
            left,
            top,
            max(
                10.0,
                self.width()
                - left
                - right,
            ),
            max(
                10.0,
                self.height()
                - top
                - bottom,
            ),
        )

        values = [
            value
            for _, value
            in valid
        ]

        min_value = min(
            values
        )
        max_value = max(
            values
        )

        if max_value == min_value:
            padding = (
                max(
                    abs(max_value)
                    * 0.05,
                    1.0,
                )
            )
            min_value -= padding
            max_value += padding
        else:
            padding = (
                (
                    max_value
                    - min_value
                )
                * 0.08
            )
            min_value -= padding
            max_value += padding

        first_time = valid[0][0]
        last_time = valid[-1][0]

        time_span = max(
            (
                last_time
                - first_time
            ).total_seconds(),
            1.0,
        )

        # Grid horizontal + valores.
        normal_font = QFont(
            painter.font()
        )
        normal_font.setBold(False)
        painter.setFont(
            normal_font
        )

        for step in range(5):
            ratio = step / 4
            y = (
                chart.bottom()
                - chart.height()
                * ratio
            )

            painter.setPen(
                QPen(
                    grid_color,
                    1,
                )
            )
            painter.drawLine(
                int(chart.left()),
                int(y),
                int(chart.right()),
                int(y),
            )

            value = (
                min_value
                + (
                    max_value
                    - min_value
                )
                * ratio
            )

            painter.setPen(
                muted_color
            )
            painter.drawText(
                QRectF(
                    2,
                    y - 10,
                    54,
                    20,
                ),
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignVCenter,
                self.value_formatter(
                    value
                ),
            )

        def position(
            timestamp: datetime,
            value: float,
        ) -> tuple[float, float]:
            x_ratio = (
                (
                    timestamp
                    - first_time
                ).total_seconds()
                / time_span
            )

            y_ratio = (
                (
                    value
                    - min_value
                )
                / (
                    max_value
                    - min_value
                )
            )

            return (
                chart.left()
                + chart.width()
                * x_ratio,
                chart.bottom()
                - chart.height()
                * y_ratio,
            )

        path = QPainterPath()

        first_x, first_y = position(
            valid[0][0],
            valid[0][1],
        )
        path.moveTo(
            first_x,
            first_y,
        )

        for timestamp, value in valid[1:]:
            x, y = position(
                timestamp,
                value,
            )
            path.lineTo(
                x,
                y,
            )

        painter.setPen(
            QPen(
                line_color,
                2.0,
            )
        )
        painter.drawPath(
            path
        )

        painter.setBrush(
            line_color
        )

        for timestamp, value in valid:
            x, y = position(
                timestamp,
                value,
            )
            painter.drawEllipse(
                QRectF(
                    x - 2.5,
                    y - 2.5,
                    5,
                    5,
                )
            )

        painter.setPen(
            muted_color
        )

        span_hours = (
            (
                last_time
                - first_time
            ).total_seconds()
            / 3600
        )

        if span_hours >= 24:
            left_label = (
                first_time.strftime(
                    "%d/%m %H:%M"
                )
            )
            right_label = (
                last_time.strftime(
                    "%d/%m %H:%M"
                )
            )
        else:
            left_label = (
                first_time.strftime(
                    "%H:%M"
                )
            )
            right_label = (
                last_time.strftime(
                    "%H:%M"
                )
            )

        painter.drawText(
            QRectF(
                chart.left(),
                chart.bottom() + 6,
                chart.width() / 2,
                22,
            ),
            Qt.AlignmentFlag.AlignLeft
            | Qt.AlignmentFlag.AlignVCenter,
            left_label,
        )

        painter.drawText(
            QRectF(
                chart.center().x(),
                chart.bottom() + 6,
                chart.width() / 2,
                22,
            ),
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignVCenter,
            right_label,
        )


class MetricCard(QFrame):
    def __init__(
        self,
        label: str,
        value: str,
        parent=None,
    ):
        super().__init__(
            parent
        )

        self.setFrameShape(
            QFrame.Shape.StyledPanel
        )

        layout = QVBoxLayout(
            self
        )
        layout.setContentsMargins(
            10,
            8,
            10,
            8,
        )
        layout.setSpacing(
            2
        )

        label_widget = QLabel(
            label
        )
        label_widget.setStyleSheet(
            "color: #777;"
        )

        value_widget = QLabel(
            value
        )

        font = QFont()
        font.setPointSize(
            12
        )
        font.setBold(
            True
        )
        value_widget.setFont(
            font
        )

        layout.addWidget(
            label_widget
        )
        layout.addWidget(
            value_widget
        )


class VideoDetailDialog(QDialog):
    def __init__(
        self,
        *,
        result,
        snapshots: list[
            MetricSnapshot
        ],
        parent=None,
    ):
        super().__init__(
            parent
        )

        self.result = result

        # DB entrega newest -> oldest.
        # Para gráficos/table derivada queremos oldest -> newest.
        self.snapshots = list(
            reversed(
                snapshots
            )
        )

        self.history_rows = (
            self._derive_history_rows()
        )

        self.setWindowTitle(
            "Detalle · Viral Radar"
        )
        self.resize(
            1120,
            820,
        )

        self._build_ui()

    def _derive_history_rows(
        self,
    ) -> list[dict]:
        rows: list[
            dict
        ] = []

        chronological = (
            self.snapshots
        )

        for index, snapshot in enumerate(
            chronological
        ):
            recent = [
                chronological[index]
            ]

            if index >= 1:
                recent.append(
                    chronological[
                        index - 1
                    ]
                )

            if index >= 2:
                recent.append(
                    chronological[
                        index - 2
                    ]
                )

            trend = (
                calculate_trend_metrics(
                    recent
                )
            )

            live = (
                calculate_live_viral_score(
                    snapshot.viral_score,
                    trend,
                )
            )

            rows.append(
                {
                    "captured_at": (
                        snapshot.captured_at
                    ),
                    "views": (
                        snapshot.views
                    ),
                    "likes": (
                        snapshot.likes
                    ),
                    "comments": (
                        snapshot.comments
                    ),
                    "base_viral": (
                        snapshot.viral_score
                    ),
                    "live_viral": (
                        live
                    ),
                    "real_vh": (
                        trend.real_views_per_hour
                    ),
                    "accel": (
                        trend.acceleration_pct
                    ),
                    "confidence": (
                        trend.confidence
                    ),
                    "state": (
                        trend.state
                    ),
                }
            )

        return rows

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
            12
        )

        # ---------------------------------------------------------
        # Header
        # ---------------------------------------------------------
        header = QHBoxLayout()

        title_box = QVBoxLayout()

        title = QLabel(
            self.result.item.title
        )
        title.setWordWrap(
            True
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

        channel = QLabel(
            self.result.item.channel_title
        )
        channel.setStyleSheet(
            "color: #777;"
        )

        title_box.addWidget(
            title
        )
        title_box.addWidget(
            channel
        )

        youtube_button = QPushButton(
            "▶ Abrir en YouTube"
        )
        youtube_button.setMinimumHeight(
            38
        )
        youtube_button.clicked.connect(
            self._open_youtube
        )

        close_button = QPushButton(
            "Cerrar"
        )
        close_button.setMinimumHeight(
            38
        )
        close_button.clicked.connect(
            self.accept
        )

        header.addLayout(
            title_box,
            1,
        )
        header.addWidget(
            youtube_button
        )
        header.addWidget(
            close_button
        )

        root.addLayout(
            header
        )

        # ---------------------------------------------------------
        # Resumen
        # ---------------------------------------------------------
        cards = QGridLayout()
        cards.setSpacing(
            8
        )

        trend = (
            self.result.trend
        )

        cards.addWidget(
            MetricCard(
                "Views",
                f"{self.result.item.views:,}",
            ),
            0,
            0,
        )

        cards.addWidget(
            MetricCard(
                "Live Viral",
                (
                    f"{self.result.effective_viral_score:.1f}"
                ),
            ),
            0,
            1,
        )

        cards.addWidget(
            MetricCard(
                "Real v/h",
                (
                    f"{trend.real_views_per_hour:,.0f}"
                    if (
                        trend
                        and trend.real_views_per_hour
                        is not None
                    )
                    else "-"
                ),
            ),
            0,
            2,
        )

        cards.addWidget(
            MetricCard(
                "Estado",
                (
                    _state_label(
                        trend.state
                    )
                    if trend
                    else "… Warm-up"
                ),
            ),
            0,
            3,
        )

        relevance = (
            self.result.relevance
        )

        cards.addWidget(
            MetricCard(
                "Nicho",
                (
                    str(
                        relevance.niche_score
                    )
                    if relevance
                    else "-"
                ),
            ),
            1,
            0,
        )

        cards.addWidget(
            MetricCard(
                "Oportunidad",
                (
                    f"{self.result.opportunity_score:.1f}"
                    if (
                        self.result.opportunity_score
                        is not None
                    )
                    else "-"
                ),
            ),
            1,
            1,
        )

        cards.addWidget(
            MetricCard(
                "Snapshots",
                str(
                    len(
                        self.history_rows
                    )
                ),
            ),
            1,
            2,
        )

        cards.addWidget(
            MetricCard(
                "Δ Views",
                self._views_delta_text(),
            ),
            1,
            3,
        )

        root.addLayout(
            cards
        )

        tabs = QTabWidget()

        tabs.addTab(
            self._build_evolution_tab(),
            "Evolución",
        )

        tabs.addTab(
            self._build_snapshots_tab(),
            "Snapshots",
        )

        tabs.addTab(
            self._build_analysis_tab(),
            "IA / Contenido",
        )

        root.addWidget(
            tabs,
            1,
        )

    def _views_delta_text(
        self,
    ) -> str:
        if len(
            self.history_rows
        ) < 2:
            return "-"

        delta = (
            self.history_rows[-1]["views"]
            - self.history_rows[0]["views"]
        )

        sign = (
            "+"
            if delta >= 0
            else ""
        )

        return (
            f"{sign}{delta:,}"
        )

    def _build_evolution_tab(
        self,
    ) -> QWidget:
        page = QWidget()

        page_layout = QVBoxLayout(
            page
        )
        page_layout.setContentsMargins(
            8,
            8,
            8,
            8,
        )
        page_layout.setSpacing(
            10
        )

        if not self.history_rows:
            empty = QLabel(
                "Este video todavía no tiene snapshots históricos."
            )
            empty.setAlignment(
                Qt.AlignmentFlag.AlignCenter
            )
            empty.setStyleSheet(
                "color: #777;"
            )
            page_layout.addWidget(
                empty,
                1,
            )
            return page

        summary = QFrame()
        summary.setFrameShape(
            QFrame.Shape.StyledPanel
        )

        summary_layout = QGridLayout(
            summary
        )

        first = (
            self.history_rows[0]
        )
        last = (
            self.history_rows[-1]
        )

        peak_vh_values = [
            row["real_vh"]
            for row in self.history_rows
            if row["real_vh"] is not None
        ]

        peak_live_values = [
            row["live_viral"]
            for row in self.history_rows
        ]

        summary_layout.addWidget(
            QLabel("Primer snapshot:"),
            0,
            0,
        )
        summary_layout.addWidget(
            QLabel(
                first["captured_at"].strftime(
                    "%d/%m/%Y %H:%M:%S"
                )
            ),
            0,
            1,
        )

        summary_layout.addWidget(
            QLabel("Último snapshot:"),
            0,
            2,
        )
        summary_layout.addWidget(
            QLabel(
                last["captured_at"].strftime(
                    "%d/%m/%Y %H:%M:%S"
                )
            ),
            0,
            3,
        )

        summary_layout.addWidget(
            QLabel("Views iniciales:"),
            1,
            0,
        )
        summary_layout.addWidget(
            QLabel(
                f"{first['views']:,}"
            ),
            1,
            1,
        )

        summary_layout.addWidget(
            QLabel("Views últimas:"),
            1,
            2,
        )
        summary_layout.addWidget(
            QLabel(
                f"{last['views']:,}"
            ),
            1,
            3,
        )

        summary_layout.addWidget(
            QLabel("Pico Real v/h:"),
            2,
            0,
        )
        summary_layout.addWidget(
            QLabel(
                (
                    f"{max(peak_vh_values):,.0f}"
                    if peak_vh_values
                    else "-"
                )
            ),
            2,
            1,
        )

        summary_layout.addWidget(
            QLabel("Pico Live Viral:"),
            2,
            2,
        )
        summary_layout.addWidget(
            QLabel(
                (
                    f"{max(peak_live_values):.1f}"
                    if peak_live_values
                    else "-"
                )
            ),
            2,
            3,
        )

        page_layout.addWidget(
            summary
        )

        scroll = QScrollArea()
        scroll.setWidgetResizable(
            True
        )
        scroll.setFrameShape(
            QFrame.Shape.NoFrame
        )

        content = QWidget()

        charts_layout = QVBoxLayout(
            content
        )
        charts_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )
        charts_layout.setSpacing(
            8
        )

        views_chart = LineHistoryChart(
            "Views"
        )
        views_chart.set_points(
            [
                (
                    row["captured_at"],
                    float(
                        row["views"]
                    ),
                )
                for row in self.history_rows
            ]
        )

        velocity_chart = (
            LineHistoryChart(
                "Real views/hour"
            )
        )
        velocity_chart.set_points(
            [
                (
                    row["captured_at"],
                    (
                        float(
                            row["real_vh"]
                        )
                        if (
                            row["real_vh"]
                            is not None
                        )
                        else None
                    ),
                )
                for row in self.history_rows
            ]
        )

        viral_chart = (
            LineHistoryChart(
                "Live Viral Score",
                value_formatter=lambda value:
                    f"{value:.1f}",
            )
        )
        viral_chart.set_points(
            [
                (
                    row["captured_at"],
                    float(
                        row["live_viral"]
                    ),
                )
                for row in self.history_rows
            ]
        )

        charts_layout.addWidget(
            views_chart
        )
        charts_layout.addWidget(
            velocity_chart
        )
        charts_layout.addWidget(
            viral_chart
        )

        scroll.setWidget(
            content
        )

        page_layout.addWidget(
            scroll,
            1,
        )

        return page

    def _build_snapshots_tab(
        self,
    ) -> QWidget:
        page = QWidget()

        layout = QVBoxLayout(
            page
        )
        layout.setContentsMargins(
            8,
            8,
            8,
            8,
        )

        table = QTableWidget()
        table.setColumnCount(
            11
        )

        table.setHorizontalHeaderLabels(
            [
                "Fecha",
                "Views",
                "Δ Views",
                "Real v/h",
                "Accel",
                "Conf",
                "Estado",
                "Base",
                "Live Viral",
                "Likes",
                "Comments",
            ]
        )

        # Más reciente arriba para lectura.
        display_rows = list(
            reversed(
                self.history_rows
            )
        )

        table.setRowCount(
            len(
                display_rows
            )
        )

        previous_views_by_time = {}

        for index, row in enumerate(
            self.history_rows
        ):
            previous = (
                self.history_rows[
                    index - 1
                ]["views"]
                if index > 0
                else None
            )

            previous_views_by_time[
                row["captured_at"]
            ] = previous

        for table_row, row in enumerate(
            display_rows
        ):
            previous = (
                previous_views_by_time[
                    row["captured_at"]
                ]
            )

            delta = (
                row["views"] - previous
                if previous is not None
                else None
            )

            values = [
                row["captured_at"].strftime(
                    "%d/%m %H:%M:%S"
                ),
                f"{row['views']:,}",
                (
                    f"{delta:+,}"
                    if delta is not None
                    else "-"
                ),
                (
                    f"{row['real_vh']:,.0f}"
                    if (
                        row["real_vh"]
                        is not None
                    )
                    else "-"
                ),
                (
                    f"{row['accel']:+.0f}%"
                    if (
                        row["accel"]
                        is not None
                    )
                    else "-"
                ),
                f"{row['confidence'] * 100:.0f}%",
                _state_label(
                    row["state"]
                ),
                f"{row['base_viral']:.1f}",
                f"{row['live_viral']:.1f}",
                f"{row['likes']:,}",
                f"{row['comments']:,}",
            ]

            for column, value in enumerate(
                values
            ):
                item = QTableWidgetItem(
                    value
                )

                if column in (
                    1,
                    2,
                    3,
                    4,
                    5,
                    7,
                    8,
                    9,
                    10,
                ):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight
                        | Qt.AlignmentFlag.AlignVCenter
                    )

                table.setItem(
                    table_row,
                    column,
                    item,
                )

        table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        table.setAlternatingRowColors(
            True
        )
        table.setSortingEnabled(
            False
        )

        header = (
            table.horizontalHeader()
        )
        header.setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.Stretch,
        )

        layout.addWidget(
            table
        )

        return page

    def _build_analysis_tab(
        self,
    ) -> QWidget:
        page = QWidget()

        scroll = QScrollArea()
        scroll.setWidgetResizable(
            True
        )
        scroll.setFrameShape(
            QFrame.Shape.NoFrame
        )

        content = QWidget()
        layout = QVBoxLayout(
            content
        )
        layout.setContentsMargins(
            12,
            12,
            12,
            12,
        )
        layout.setSpacing(
            10
        )

        relevance = (
            self.result.relevance
        )

        if relevance is None:
            info = QLabel(
                "Este resultado no tiene análisis de IA "
                "en la vista actual.\n\n"
                "Puedes volver a Analizar caché con "
                "\"Usar IA\" activado."
            )
            info.setWordWrap(
                True
            )
            info.setStyleSheet(
                "color: #777;"
            )
            layout.addWidget(
                info
            )
        else:
            source = getattr(
                self.result,
                "relevance_source",
                None,
            )

            source_label = {
                "cache": "Caché inteligente",
                "ollama": "Ollama (análisis nuevo)",
                "embedded": "IA integrada GGUF (análisis nuevo)",
            }.get(
                source,
                "Disponible en memoria",
            )

            fields = [
                (
                    "Fuente del análisis",
                    source_label,
                ),
                (
                    "Relevante",
                    (
                        "Sí"
                        if relevance.is_relevant
                        else "No"
                    ),
                ),
                (
                    "Nicho",
                    str(
                        relevance.niche_score
                    ),
                ),
                (
                    "Tema",
                    relevance.topic,
                ),
                (
                    "Subtema",
                    relevance.subtopic,
                ),
                (
                    "Formato",
                    relevance.content_format,
                ),
                (
                    "Hook",
                    relevance.hook_type,
                ),
                (
                    "Significado detectado",
                    relevance.detected_meaning,
                ),
                (
                    "Por qué es relevante",
                    relevance.why_relevant,
                ),
                (
                    "Motivo de rechazo",
                    relevance.rejection_reason,
                ),
                (
                    "Keywords",
                    ", ".join(
                        relevance.keywords
                    ),
                ),
            ]

            for label, value in fields:
                if not value:
                    continue

                frame = QFrame()
                frame.setFrameShape(
                    QFrame.Shape.StyledPanel
                )

                frame_layout = QVBoxLayout(
                    frame
                )
                frame_layout.setContentsMargins(
                    10,
                    8,
                    10,
                    8,
                )

                key = QLabel(
                    label
                )
                key_font = QFont()
                key_font.setBold(
                    True
                )
                key.setFont(
                    key_font
                )

                val = QLabel(
                    str(
                        value
                    )
                )
                val.setWordWrap(
                    True
                )

                frame_layout.addWidget(
                    key
                )
                frame_layout.addWidget(
                    val
                )

                layout.addWidget(
                    frame
                )

        description = (
            self.result.item.description
            .strip()
        )

        if description:
            frame = QFrame()
            frame.setFrameShape(
                QFrame.Shape.StyledPanel
            )

            frame_layout = QVBoxLayout(
                frame
            )
            frame_layout.setContentsMargins(
                10,
                8,
                10,
                8,
            )

            key = QLabel(
                "Descripción de YouTube"
            )
            key_font = QFont()
            key_font.setBold(
                True
            )
            key.setFont(
                key_font
            )

            val = QLabel(
                description
            )
            val.setWordWrap(
                True
            )
            val.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )

            frame_layout.addWidget(
                key
            )
            frame_layout.addWidget(
                val
            )

            layout.addWidget(
                frame
            )

        layout.addStretch(
            1
        )

        scroll.setWidget(
            content
        )

        page_layout = QVBoxLayout(
            page
        )
        page_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )
        page_layout.addWidget(
            scroll
        )

        return page

    def _open_youtube(
        self,
    ) -> None:
        url = (
            self.result.item.url
        )

        if url:
            QDesktopServices.openUrl(
                QUrl(
                    url
                )
            )
