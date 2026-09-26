from __future__ import annotations

import math

from app.domain.models import ContentItem, ScoreBreakdown


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _velocity_score(views_per_hour: float) -> float:
    # V0: escala logarítmica.
    # ~100 v/h => 20, 1k => 50, 10k => 80, 100k+ => 100.
    if views_per_hour <= 0:
        return 0.0
    return _clamp(20 + 30 * math.log10(max(views_per_hour, 1) / 100))


def _engagement_score(likes: int, comments: int, views: int) -> float:
    if views <= 0:
        return 0.0

    like_rate = likes / views
    comment_rate = comments / views

    # Heurísticas V0; luego se reemplazan por percentiles por nicho/edad.
    like_component = _clamp((like_rate / 0.08) * 100)
    comment_component = _clamp((comment_rate / 0.012) * 100)

    return 0.72 * like_component + 0.28 * comment_component


def _creator_anomaly_score(views: int, subscribers: int | None) -> float:
    if subscribers is None or subscribers <= 0:
        # Neutral cuando YouTube oculta subscribers o no hay dato.
        return 50.0

    ratio = views / subscribers
    # 0.1x => bajo, 1x => medio-alto, 10x+ => extremo.
    return _clamp(35 + 30 * math.log10(max(ratio, 0.001)))


def _freshness_score(age_hours: float) -> float:
    # Alta prioridad a primeras 24-48h, pero sin hacer que lo viejo valga cero.
    return _clamp(100 * math.exp(-age_hours / 96))


def calculate_viral_score(item: ContentItem) -> ScoreBreakdown:
    velocity = _velocity_score(item.views_per_hour)
    engagement = _engagement_score(item.likes, item.comments, item.views)
    anomaly = _creator_anomaly_score(item.views, item.channel_subscribers)
    freshness = _freshness_score(item.age_hours)

    viral = (
        velocity * 0.35
        + engagement * 0.20
        + anomaly * 0.25
        + freshness * 0.20
    )

    return ScoreBreakdown(
        velocity=round(velocity, 2),
        engagement=round(engagement, 2),
        creator_anomaly=round(anomaly, 2),
        freshness=round(freshness, 2),
        viral_score=round(_clamp(viral), 2),
    )
