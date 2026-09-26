from __future__ import annotations

from app.domain.models import MetricSnapshot, TrendMetrics

FULL_CONFIDENCE_HOURS = 0.5


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _interval_confidence(interval_hours: float | None) -> float:
    if interval_hours is None or interval_hours <= 0:
        return 0.0
    return _clamp(interval_hours / FULL_CONFIDENCE_HOURS)


def _interval_velocity(newer: MetricSnapshot, older: MetricSnapshot) -> tuple[float | None, int | None, float | None]:
    elapsed_hours = (newer.captured_at - older.captured_at).total_seconds() / 3600
    if elapsed_hours <= 0:
        return None, None, None
    views_gained = max(newer.views - older.views, 0)
    return views_gained / elapsed_hours, views_gained, elapsed_hours


def calculate_trend_metrics(snapshots: list[MetricSnapshot]) -> TrendMetrics:
    count = len(snapshots)
    if count < 2:
        return TrendMetrics(snapshot_count=count, state="warming_up")

    current_velocity, views_gained, current_interval = _interval_velocity(snapshots[0], snapshots[1])
    current_confidence = _interval_confidence(current_interval)
    if current_velocity is None:
        return TrendMetrics(snapshot_count=count, state="warming_up")

    if count < 3:
        return TrendMetrics(
            real_views_per_hour=round(current_velocity, 2),
            views_gained=views_gained,
            interval_hours=round(current_interval or 0, 3),
            confidence=round(current_confidence, 3),
            snapshot_count=count,
            state="warming_up",
        )

    previous_velocity, _, previous_interval = _interval_velocity(snapshots[1], snapshots[2])
    previous_confidence = _interval_confidence(previous_interval)
    combined_confidence = min(current_confidence, previous_confidence)

    if previous_velocity is None or previous_velocity <= 0:
        return TrendMetrics(
            real_views_per_hour=round(current_velocity, 2),
            previous_views_per_hour=round(previous_velocity, 2) if previous_velocity is not None else None,
            views_gained=views_gained,
            interval_hours=round(current_interval or 0, 3),
            previous_interval_hours=round(previous_interval, 3) if previous_interval is not None else None,
            confidence=round(combined_confidence, 3),
            snapshot_count=count,
            state="warming_up",
        )

    acceleration_pct = ((current_velocity - previous_velocity) / previous_velocity) * 100
    if combined_confidence < 0.5:
        state = "warming_up"
    elif acceleration_pct >= 25:
        state = "rising"
    elif acceleration_pct <= -25:
        state = "slowing"
    else:
        state = "stable"

    return TrendMetrics(
        real_views_per_hour=round(current_velocity, 2),
        previous_views_per_hour=round(previous_velocity, 2),
        acceleration_pct=round(acceleration_pct, 2),
        views_gained=views_gained,
        interval_hours=round(current_interval or 0, 3),
        previous_interval_hours=round(previous_interval, 3) if previous_interval is not None else None,
        confidence=round(combined_confidence, 3),
        snapshot_count=count,
        state=state,
    )
