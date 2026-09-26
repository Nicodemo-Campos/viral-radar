from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.errors import DatabaseIntegrityError

from app.domain.models import (
    ContentItem,
    MetricSnapshot,
    RelevanceAnalysis,
    ScoreBreakdown,
)


SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS videos (
    platform TEXT NOT NULL,
    external_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    channel_title TEXT NOT NULL,
    published_at TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL,
    PRIMARY KEY (platform, external_id)
);

CREATE TABLE IF NOT EXISTS metric_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    external_id TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    views INTEGER NOT NULL,
    likes INTEGER NOT NULL,
    comments INTEGER NOT NULL,
    channel_subscribers INTEGER,
    viral_score REAL NOT NULL,
    score_breakdown_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_snapshots_video_time
ON metric_snapshots(platform, external_id, captured_at);

CREATE TABLE IF NOT EXISTS profile_analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    external_id TEXT NOT NULL,
    profile_name TEXT NOT NULL,
    analyzed_at TEXT NOT NULL,
    niche_score REAL NOT NULL,
    opportunity_score REAL,
    analysis_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_profile_analysis
ON profile_analyses(profile_name, opportunity_score);

CREATE TABLE IF NOT EXISTS profile_candidates (
    profile_name TEXT NOT NULL,
    platform TEXT NOT NULL,
    external_id TEXT NOT NULL,
    discovered_at TEXT NOT NULL,
    PRIMARY KEY (profile_name, platform, external_id)
);

CREATE INDEX IF NOT EXISTS idx_profile_candidates_profile
ON profile_candidates(profile_name, discovered_at);

CREATE TABLE IF NOT EXISTS llm_analysis_cache (
    platform TEXT NOT NULL,
    external_id TEXT NOT NULL,
    profile_name TEXT NOT NULL,
    llm_fingerprint TEXT NOT NULL,
    profile_fingerprint TEXT NOT NULL,
    content_fingerprint TEXT NOT NULL,
    analyzed_at TEXT NOT NULL,
    niche_score REAL NOT NULL,
    analysis_json TEXT NOT NULL,
    PRIMARY KEY (
        platform,
        external_id,
        profile_name,
        llm_fingerprint,
        profile_fingerprint,
        content_fingerprint
    )
);

CREATE INDEX IF NOT EXISTS idx_llm_analysis_cache_profile
ON llm_analysis_cache(
    profile_name,
    platform,
    external_id
);
"""

logger = logging.getLogger(__name__)
CURRENT_DB_VERSION = 12
MIN_SNAPSHOT_INTERVAL_SECONDS = 300


class SQLiteRepository:
    def __init__(
        self,
        path: Path,
    ):
        self.path = path
        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        try:
            self.conn = sqlite3.connect(
                self.path,
                timeout=10.0,
            )
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.execute("PRAGMA busy_timeout=10000")
            self.conn.executescript(SCHEMA)
            self._run_migrations()
            self.conn.commit()
        except sqlite3.DatabaseError as exc:
            raise DatabaseIntegrityError(
                "No pude abrir o preparar la base SQLite."
            ) from exc

    def _run_migrations(self) -> None:
        row = self.conn.execute("PRAGMA user_version").fetchone()
        current = int(row[0] if row else 0)
        if current < CURRENT_DB_VERSION:
            self.conn.execute(f"PRAGMA user_version={CURRENT_DB_VERSION}")

    def quick_check(self) -> tuple[bool, str]:
        try:
            rows = self.conn.execute("PRAGMA quick_check").fetchall()
        except sqlite3.DatabaseError as exc:
            return False, str(exc)
        messages = [str(row[0]) for row in rows]
        ok = len(messages) == 1 and messages[0].lower() == "ok"
        return ok, "; ".join(messages)

    def database_stats(self) -> dict:
        tables = {}
        for table in (
            "videos",
            "metric_snapshots",
            "profile_analyses",
            "profile_candidates",
            "llm_analysis_cache",
        ):
            try:
                count = self.conn.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
            except sqlite3.DatabaseError:
                count = None
            tables[table] = count
        return {
            "path": str(self.path),
            "size_bytes": self.path.stat().st_size if self.path.exists() else 0,
            "user_version": self.conn.execute("PRAGMA user_version").fetchone()[0],
            "tables": tables,
        }

    def backup_to(self, target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        destination = sqlite3.connect(target)
        try:
            self.conn.backup(destination)
        finally:
            destination.close()
        logger.info(
            "SQLite backup created source=%s target=%s",
            self.path,
            target,
        )
        return target

    def close(self) -> None:
        self.conn.close()

    def save_video(
        self,
        item: ContentItem,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO videos (
                platform,
                external_id,
                url,
                title,
                description,
                channel_id,
                channel_title,
                published_at,
                duration_seconds
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(platform, external_id)
            DO UPDATE SET
                url=excluded.url,
                title=excluded.title,
                description=excluded.description,
                channel_id=excluded.channel_id,
                channel_title=excluded.channel_title,
                published_at=excluded.published_at,
                duration_seconds=excluded.duration_seconds
            """,
            (
                item.platform,
                item.external_id,
                item.url,
                item.title,
                item.description,
                item.channel_id,
                item.channel_title,
                item.published_at.isoformat(),
                item.duration_seconds,
            ),
        )

        self.conn.commit()

    def save_candidate(
        self,
        profile_name: str,
        item: ContentItem,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO profile_candidates (
                profile_name,
                platform,
                external_id,
                discovered_at
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(
                profile_name,
                platform,
                external_id
            )
            DO UPDATE SET
                discovered_at=excluded.discovered_at
            """,
            (
                profile_name,
                item.platform,
                item.external_id,
                datetime.now(
                    timezone.utc
                ).isoformat(),
            ),
        )

        self.conn.commit()

    def save_snapshot(
        self,
        item: ContentItem,
        score: ScoreBreakdown,
    ) -> bool:
        now = datetime.now(timezone.utc)
        latest = self.conn.execute(
            """
            SELECT id, captured_at
            FROM metric_snapshots
            WHERE platform = ? AND external_id = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (item.platform, item.external_id),
        ).fetchone()

        if latest is not None:
            try:
                previous_time = datetime.fromisoformat(latest["captured_at"])
                if previous_time.tzinfo is None:
                    previous_time = previous_time.replace(tzinfo=timezone.utc)
                elapsed = (now - previous_time).total_seconds()
            except Exception:
                elapsed = MIN_SNAPSHOT_INTERVAL_SECONDS + 1

            if elapsed < MIN_SNAPSHOT_INTERVAL_SECONDS:
                self.conn.execute(
                    """
                    UPDATE metric_snapshots
                    SET captured_at = ?, views = ?, likes = ?, comments = ?,
                        channel_subscribers = ?, viral_score = ?, score_breakdown_json = ?
                    WHERE id = ?
                    """,
                    (
                        now.isoformat(),
                        item.views,
                        item.likes,
                        item.comments,
                        item.channel_subscribers,
                        score.viral_score,
                        score.model_dump_json(),
                        latest["id"],
                    ),
                )
                self.conn.commit()
                logger.debug(
                    "Snapshot coalesced platform=%s id=%s",
                    item.platform,
                    item.external_id,
                )
                return False

        self.conn.execute(
            """
            INSERT INTO metric_snapshots (
                platform, external_id, captured_at, views, likes, comments,
                channel_subscribers, viral_score, score_breakdown_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item.platform,
                item.external_id,
                now.isoformat(),
                item.views,
                item.likes,
                item.comments,
                item.channel_subscribers,
                score.viral_score,
                score.model_dump_json(),
            ),
        )
        self.conn.commit()
        return True

    def save_analysis(
        self,
        item: ContentItem,
        profile_name: str,
        relevance: RelevanceAnalysis,
        opportunity_score: float | None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO profile_analyses (
                platform,
                external_id,
                profile_name,
                analyzed_at,
                niche_score,
                opportunity_score,
                analysis_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item.platform,
                item.external_id,
                profile_name,
                datetime.now(
                    timezone.utc
                ).isoformat(),
                relevance.niche_score,
                opportunity_score,
                relevance.model_dump_json(),
            ),
        )

        self.conn.commit()

    def load_cached_relevance(
        self,
        item: ContentItem,
        profile_name: str,
        *,
        llm_fingerprint: str,
        profile_fingerprint: str,
        content_fingerprint: str,
    ) -> RelevanceAnalysis | None:
        row = self.conn.execute(
            """
            SELECT analysis_json
            FROM llm_analysis_cache
            WHERE
                platform = ?
                AND external_id = ?
                AND profile_name = ?
                AND llm_fingerprint = ?
                AND profile_fingerprint = ?
                AND content_fingerprint = ?
            LIMIT 1
            """,
            (
                item.platform,
                item.external_id,
                profile_name,
                llm_fingerprint,
                profile_fingerprint,
                content_fingerprint,
            ),
        ).fetchone()

        if row is None:
            return None

        try:
            return (
                RelevanceAnalysis
                .model_validate_json(
                    row["analysis_json"]
                )
            )
        except Exception:
            # Cache incompatible/antiguo:
            # se considera miss en vez de romper la app.
            return None

    def save_cached_relevance(
        self,
        item: ContentItem,
        profile_name: str,
        relevance: RelevanceAnalysis,
        *,
        llm_fingerprint: str,
        profile_fingerprint: str,
        content_fingerprint: str,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO llm_analysis_cache (
                platform,
                external_id,
                profile_name,
                llm_fingerprint,
                profile_fingerprint,
                content_fingerprint,
                analyzed_at,
                niche_score,
                analysis_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(
                platform,
                external_id,
                profile_name,
                llm_fingerprint,
                profile_fingerprint,
                content_fingerprint
            )
            DO UPDATE SET
                analyzed_at=excluded.analyzed_at,
                niche_score=excluded.niche_score,
                analysis_json=excluded.analysis_json
            """,
            (
                item.platform,
                item.external_id,
                profile_name,
                llm_fingerprint,
                profile_fingerprint,
                content_fingerprint,
                datetime.now(
                    timezone.utc
                ).isoformat(),
                relevance.niche_score,
                relevance.model_dump_json(),
            ),
        )

        self.conn.commit()

    def clear_cached_relevance(
        self,
        *,
        profile_name: str | None = None,
    ) -> int:
        if profile_name:
            cursor = self.conn.execute(
                """
                DELETE FROM llm_analysis_cache
                WHERE profile_name = ?
                """,
                (
                    profile_name,
                ),
            )
        else:
            cursor = self.conn.execute(
                """
                DELETE FROM llm_analysis_cache
                """
            )

        self.conn.commit()

        return max(
            cursor.rowcount,
            0,
        )

    def load_cached_candidates(
        self,
        profile_name: str,
        *,
        published_within_hours: int,
        limit: int,
    ) -> list[ContentItem]:
        cutoff = (
            datetime.now(
                timezone.utc
            )
            - timedelta(
                hours=published_within_hours
            )
        ).isoformat()

        mapped_sql = """
        WITH latest AS (
            SELECT ms.*
            FROM metric_snapshots AS ms
            INNER JOIN (
                SELECT
                    platform,
                    external_id,
                    MAX(id) AS max_id
                FROM metric_snapshots
                GROUP BY
                    platform,
                    external_id
            ) AS newest
            ON ms.id = newest.max_id
        )
        SELECT
            v.platform,
            v.external_id,
            v.url,
            v.title,
            v.description,
            v.channel_id,
            v.channel_title,
            v.published_at,
            v.duration_seconds,
            latest.views,
            latest.likes,
            latest.comments,
            latest.channel_subscribers
        FROM profile_candidates AS pc
        INNER JOIN videos AS v
            ON v.platform = pc.platform
            AND v.external_id = pc.external_id
        INNER JOIN latest
            ON latest.platform = v.platform
            AND latest.external_id = v.external_id
        WHERE
            pc.profile_name = ?
            AND v.published_at >= ?
        ORDER BY
            latest.viral_score DESC
        LIMIT ?
        """

        rows = self.conn.execute(
            mapped_sql,
            (
                profile_name,
                cutoff,
                limit,
            ),
        ).fetchall()

        # Compatibilidad con cache pre-V0.25.
        if not rows:
            fallback_sql = """
            WITH latest AS (
                SELECT ms.*
                FROM metric_snapshots AS ms
                INNER JOIN (
                    SELECT
                        platform,
                        external_id,
                        MAX(id) AS max_id
                    FROM metric_snapshots
                    GROUP BY
                        platform,
                        external_id
                ) AS newest
                ON ms.id = newest.max_id
            )
            SELECT
                v.platform,
                v.external_id,
                v.url,
                v.title,
                v.description,
                v.channel_id,
                v.channel_title,
                v.published_at,
                v.duration_seconds,
                latest.views,
                latest.likes,
                latest.comments,
                latest.channel_subscribers
            FROM videos AS v
            INNER JOIN latest
                ON latest.platform = v.platform
                AND latest.external_id = v.external_id
            WHERE
                v.published_at >= ?
            ORDER BY
                latest.viral_score DESC
            LIMIT ?
            """

            rows = self.conn.execute(
                fallback_sql,
                (
                    cutoff,
                    limit,
                ),
            ).fetchall()

        return [
            ContentItem(
                platform=row["platform"],
                external_id=row["external_id"],
                url=row["url"],
                title=row["title"],
                description=row["description"],
                channel_id=row["channel_id"],
                channel_title=row["channel_title"],
                published_at=(
                    datetime.fromisoformat(
                        row["published_at"]
                    )
                ),
                duration_seconds=(
                    row["duration_seconds"]
                ),
                views=row["views"],
                likes=row["likes"],
                comments=row["comments"],
                channel_subscribers=(
                    row[
                        "channel_subscribers"
                    ]
                ),
            )
            for row in rows
        ]

    def get_recent_snapshots(
        self,
        platform: str,
        external_id: str,
        *,
        limit: int = 3,
    ) -> list[MetricSnapshot]:
        rows = self.conn.execute(
            """
            SELECT
                captured_at,
                views,
                likes,
                comments,
                viral_score
            FROM metric_snapshots
            WHERE
                platform = ?
                AND external_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (
                platform,
                external_id,
                limit,
            ),
        ).fetchall()

        return [
            MetricSnapshot(
                captured_at=(
                    datetime.fromisoformat(
                        row["captured_at"]
                    )
                ),
                views=row["views"],
                likes=row["likes"],
                comments=row["comments"],
                viral_score=(
                    row["viral_score"]
                ),
            )
            for row in rows
        ]
