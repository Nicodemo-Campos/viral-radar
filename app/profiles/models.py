from __future__ import annotations

from pydantic import BaseModel, Field


class SearchProfile(BaseModel):
    name: str
    description: str

    search_queries: list[str] = Field(default_factory=list)
    topic_signals: list[str] = Field(default_factory=list)

    # Compatibilidad con perfiles anteriores.
    keywords: list[str] = Field(default_factory=list)

    exclude_keywords: list[str] = Field(default_factory=list)

    languages: list[str] = Field(default_factory=lambda: ["en", "es"])
    regions: list[str] = Field(default_factory=list)

    published_within_hours: int = Field(default=72, ge=1, le=24 * 365)
    max_duration_seconds: int = Field(default=180, ge=1, le=240)
    min_views: int = Field(default=1000, ge=0)

    viral_score_min: float = Field(default=55, ge=0, le=100)
    niche_score_min: float = Field(default=70, ge=0, le=100)
    llm_candidate_limit: int = Field(default=20, ge=1, le=100)

    # V0.25: limita cuántas búsquedas de YouTube hace un refresh.
    max_search_queries_per_run: int = Field(default=5, ge=1, le=20)
