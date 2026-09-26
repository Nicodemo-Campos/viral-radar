from __future__ import annotations

from datetime import (
    datetime,
    timezone,
)
from pathlib import Path

from app.domain.models import (
    ContentItem,
    ScoreBreakdown,
)
from app.errors import (
    friendly_error_from_traceback,
)
from app.storage.sqlite import (
    SQLiteRepository,
)


def _item(
    views: int,
) -> ContentItem:
    return ContentItem(
        platform="youtube",
        external_id="video",
        url="https://youtube.com/watch?v=video",
        title="Test",
        description="",
        channel_id="channel",
        channel_title="Channel",
        published_at=datetime.now(
            timezone.utc
        ),
        duration_seconds=30,
        views=views,
        likes=10,
        comments=2,
    )


def _score() -> ScoreBreakdown:
    return ScoreBreakdown(
        velocity=10,
        engagement=10,
        creator_anomaly=10,
        freshness=10,
        viral_score=10,
    )


def test_snapshots_too_close_are_coalesced(
    tmp_path: Path,
):
    repo = SQLiteRepository(
        tmp_path / "test.db"
    )

    assert repo.save_snapshot(
        _item(100),
        _score(),
    ) is True

    assert repo.save_snapshot(
        _item(150),
        _score(),
    ) is False

    snapshots = (
        repo.get_recent_snapshots(
            "youtube",
            "video",
            limit=10,
        )
    )

    assert len(snapshots) == 1
    assert snapshots[0].views == 150

    repo.close()


def test_backup_and_integrity(
    tmp_path: Path,
):
    repo = SQLiteRepository(
        tmp_path / "source.db"
    )

    repo.save_snapshot(
        _item(100),
        _score(),
    )

    ok, detail = (
        repo.quick_check()
    )

    assert ok, detail

    target = (
        tmp_path
        / "backup.db"
    )

    repo.backup_to(
        target
    )

    repo.close()

    assert target.exists()
    assert target.stat().st_size > 0

    backup = SQLiteRepository(
        target
    )

    ok, detail = (
        backup.quick_check()
    )

    assert ok, detail
    backup.close()


def test_friendly_errors():
    title, message = (
        friendly_error_from_traceback(
            "app.errors.YouTubeQuotaError: quota exceeded"
        )
    )

    assert "Cuota" in title
    assert "cuota" in message.lower()

    title, message = (
        friendly_error_from_traceback(
            "sqlite3.OperationalError: database is locked"
        )
    )

    assert "ocupada" in title.lower()
