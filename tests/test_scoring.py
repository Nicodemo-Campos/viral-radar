from datetime import datetime, timedelta, timezone

from app.domain.models import ContentItem
from app.scoring.viral import calculate_viral_score


def make_item(
    *,
    views: int,
    likes: int,
    comments: int,
    subscribers: int,
    age_hours: int,
) -> ContentItem:
    return ContentItem(
        platform="youtube",
        external_id="x",
        url="https://example.com/x",
        title="test",
        channel_id="c",
        channel_title="channel",
        published_at=datetime.now(timezone.utc) - timedelta(hours=age_hours),
        duration_seconds=30,
        views=views,
        likes=likes,
        comments=comments,
        channel_subscribers=subscribers,
    )


def test_stronger_video_scores_higher():
    weak = make_item(
        views=5_000,
        likes=100,
        comments=10,
        subscribers=100_000,
        age_hours=48,
    )
    strong = make_item(
        views=250_000,
        likes=20_000,
        comments=2_000,
        subscribers=10_000,
        age_hours=12,
    )

    assert (
        calculate_viral_score(strong).viral_score
        > calculate_viral_score(weak).viral_score
    )
