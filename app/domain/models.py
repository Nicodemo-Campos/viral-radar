from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class ContentItem(BaseModel):
    platform: str
    external_id: str
    url: str
    title: str
    description: str = ""
    channel_id: str
    channel_title: str
    published_at: datetime
    duration_seconds: int

    views: int = 0
    likes: int = 0
    comments: int = 0
    channel_subscribers: Optional[int] = None

    @property
    def age_hours(self) -> float:
        now = datetime.now(self.published_at.tzinfo)
        return max((now - self.published_at).total_seconds() / 3600, 0.05)

    @property
    def views_per_hour(self) -> float:
        return self.views / self.age_hours


class ScoreBreakdown(BaseModel):
    velocity: float = Field(ge=0, le=100)
    engagement: float = Field(ge=0, le=100)
    creator_anomaly: float = Field(ge=0, le=100)
    freshness: float = Field(ge=0, le=100)
    viral_score: float = Field(ge=0, le=100)


class RelevanceAnalysis(BaseModel):
    is_relevant: bool
    niche_score: int = Field(ge=0, le=100)
    topic: str
    subtopic: str = ""
    content_format: str = ""
    hook_type: str = ""
    why_relevant: str = ""
    rejection_reason: str = ""
    detected_meaning: str = ""
    keywords: list[str] = Field(default_factory=list)


class MetricSnapshot(BaseModel):
    captured_at: datetime
    views: int
    likes: int = 0
    comments: int = 0
    viral_score: float = 0.0


class TrendMetrics(BaseModel):
    real_views_per_hour: float | None = None
    previous_views_per_hour: float | None = None
    acceleration_pct: float | None = None
    views_gained: int | None = None
    interval_hours: float | None = None
    previous_interval_hours: float | None = None
    confidence: float = Field(default=0.0, ge=0, le=1)
    snapshot_count: int = 0
    state: Literal["warming_up", "rising", "stable", "slowing"] = "warming_up"


class RankedContent(BaseModel):
    item: ContentItem
    viral: ScoreBreakdown
    live_viral_score: float | None = None
    relevance: RelevanceAnalysis | None = None
    relevance_source: Literal["cache", "ollama", "embedded"] | None = None
    opportunity_score: float | None = None
    trend: TrendMetrics | None = None

    @property
    def effective_viral_score(self) -> float:
        return self.live_viral_score if self.live_viral_score is not None else self.viral.viral_score
