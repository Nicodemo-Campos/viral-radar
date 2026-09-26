from app.domain.models import TrendMetrics
from app.scoring.live import calculate_live_viral_score


def test_no_trend_keeps_base_score():
    assert calculate_live_viral_score(60, None) == 60


def test_rising_signal_can_raise_live_score():
    trend = TrendMetrics(
        real_views_per_hour=5000,
        previous_views_per_hour=2000,
        acceleration_pct=150,
        confidence=1.0,
        snapshot_count=3,
        state="rising",
    )
    assert calculate_live_viral_score(50, trend) > 50


def test_low_confidence_limits_effect():
    trend = TrendMetrics(
        real_views_per_hour=10000,
        previous_views_per_hour=1000,
        acceleration_pct=900,
        confidence=0.05,
        snapshot_count=3,
        state="warming_up",
    )
    assert calculate_live_viral_score(50, trend) < 55
