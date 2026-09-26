from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.domain.models import (
    ContentItem,
    RelevanceAnalysis,
)
from app.llm.cache import (
    content_fingerprint,
    llm_fingerprint,
    profile_fingerprint,
)
from app.storage.sqlite import SQLiteRepository


class DummyLLM:
    def __init__(self, model: str):
        self.model = model


class DummyProfile:
    def __init__(self, signal: str):
        self.signal = signal

    def model_dump(self, mode="json"):
        return {
            "signal": self.signal,
        }


def _item(title: str) -> ContentItem:
    return ContentItem(
        platform="youtube",
        external_id="abc",
        url="https://youtube.com/watch?v=abc",
        title=title,
        description="description",
        channel_id="channel",
        channel_title="Channel",
        published_at=datetime.now(timezone.utc),
        duration_seconds=30,
        views=100,
        likes=5,
        comments=1,
    )


def test_fingerprints_change():
    assert (
        llm_fingerprint(DummyLLM("a"))
        != llm_fingerprint(DummyLLM("b"))
    )

    assert (
        profile_fingerprint(DummyProfile("python"))
        != profile_fingerprint(DummyProfile("drawing"))
    )

    assert (
        content_fingerprint(_item("A"))
        != content_fingerprint(_item("B"))
    )


def test_repository_round_trip(tmp_path: Path):
    repo = SQLiteRepository(
        tmp_path / "test.db"
    )

    item = _item("Python")
    analysis = RelevanceAnalysis(
        is_relevant=True,
        niche_score=90,
        topic="Python",
    )

    kwargs = {
        "llm_fingerprint": "llm",
        "profile_fingerprint": "profile",
        "content_fingerprint": "content",
    }

    assert (
        repo.load_cached_relevance(
            item,
            "programming",
            **kwargs,
        )
        is None
    )

    repo.save_cached_relevance(
        item,
        "programming",
        analysis,
        **kwargs,
    )

    loaded = repo.load_cached_relevance(
        item,
        "programming",
        **kwargs,
    )

    assert loaded is not None
    assert loaded.niche_score == 90
    assert loaded.topic == "Python"

    repo.close()
