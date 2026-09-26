from __future__ import annotations

import math

from app.domain.models import TrendMetrics


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _real_velocity_score(views_per_hour: float) -> float:
    if views_per_hour <= 0:
        return 0.0
    return _clamp(20 + 30 * math.log10(max(views_per_hour, 1) / 100))


def _acceleration_score(acceleration_pct: float) -> float:
    return _clamp(50 + 50 * math.tanh(acceleration_pct / 100))


def calculate_live_viral_score(base_viral_score: float, trend: TrendMetrics | None) -> float:
    if trend is None or trend.real_views_per_hour is None:
        return round(base_viral_score, 2)

    confidence = max(0.0, min(1.0, trend.confidence))
    velocity = _real_velocity_score(trend.real_views_per_hour)
    velocity_weight = 0.30 * confidence

    acceleration_weight = 0.0
    acceleration = 50.0
    if trend.acceleration_pct is not None:
        acceleration = _acceleration_score(trend.acceleration_pct)
        acceleration_weight = 0.15 * confidence

    base_weight = 1.0 - velocity_weight - acceleration_weight
    live = base_viral_score * base_weight + velocity * velocity_weight + acceleration * acceleration_weight
    return round(_clamp(live), 2)
