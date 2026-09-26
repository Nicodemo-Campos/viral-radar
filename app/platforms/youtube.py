from __future__ import annotations

import asyncio
import logging
import re
from datetime import (
    datetime,
    timedelta,
    timezone,
)
from typing import Iterable

import httpx

from app.domain.models import ContentItem
from app.errors import (
    NetworkUnavailableError,
    YouTubeAPIError,
    YouTubeAuthError,
    YouTubeQuotaError,
)
from app.platforms.base import PlatformProvider
from app.profiles.models import SearchProfile


logger = logging.getLogger(__name__)

YOUTUBE_API = (
    "https://www.googleapis.com/youtube/v3"
)

_RETRYABLE_STATUS = {
    429,
    500,
    502,
    503,
    504,
}


def _chunks(
    values: list[str],
    size: int = 50,
) -> Iterable[list[str]]:
    for i in range(
        0,
        len(values),
        size,
    ):
        yield values[
            i : i + size
        ]


_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?T"
    r"(?:(?P<hours>\d+)H)?"
    r"(?:(?P<minutes>\d+)M)?"
    r"(?:(?P<seconds>\d+)S)?$"
)


def parse_iso8601_duration(
    value: str,
) -> int:
    match = _DURATION_RE.match(
        value or ""
    )

    if not match:
        return 0

    parts = {
        key: int(
            part or 0
        )
        for key, part
        in match.groupdict().items()
    }

    return (
        parts["days"] * 86400
        + parts["hours"] * 3600
        + parts["minutes"] * 60
        + parts["seconds"]
    )


def _error_payload(
    response: httpx.Response,
) -> tuple[str, str]:
    message = ""
    reason = ""

    try:
        payload = response.json()
        error = payload.get(
            "error",
            {},
        )
        message = str(
            error.get(
                "message",
                "",
            )
        )

        errors = error.get(
            "errors",
            [],
        )

        if errors:
            reason = str(
                errors[0].get(
                    "reason",
                    "",
                )
            )
    except Exception:
        message = (
            response.text[:300]
            if response.text
            else ""
        )

    return (
        message,
        reason,
    )


def _raise_youtube_error(
    response: httpx.Response,
) -> None:
    status = (
        response.status_code
    )
    message, reason = (
        _error_payload(
            response
        )
    )

    quota_reasons = {
        "quotaExceeded",
        "dailyLimitExceeded",
        "rateLimitExceeded",
        "userRateLimitExceeded",
    }

    auth_reasons = {
        "keyInvalid",
        "accessNotConfigured",
        "ipRefererBlocked",
        "forbidden",
    }

    if (
        status == 429
        or reason in quota_reasons
    ):
        raise YouTubeQuotaError(
            message
            or (
                "YouTube alcanzó una cuota "
                "o límite temporal."
            )
        )

    if (
        status in (
            401,
            403,
        )
        and reason in auth_reasons
    ):
        raise YouTubeAuthError(
            message
            or (
                "La API key de YouTube "
                "no está autorizada."
            )
        )

    if status == 400 and (
        "api key" in message.lower()
        or "key" in reason.lower()
    ):
        raise YouTubeAuthError(
            message
            or "API key inválida."
        )

    raise YouTubeAPIError(
        (
            f"YouTube respondió HTTP {status}. "
            f"{message}"
        ).strip()
    )


class YouTubeProvider(
    PlatformProvider
):
    def __init__(
        self,
        api_key: str,
        timeout: float = 20.0,
        max_attempts: int = 3,
    ):
        if not api_key:
            raise YouTubeAuthError(
                "Falta la API key de YouTube. "
                "Configúrala desde ⚙ Configuración."
            )

        self.api_key = api_key
        self.timeout = timeout
        self.max_attempts = max(
            1,
            max_attempts,
        )

    async def _get(
        self,
        client: httpx.AsyncClient,
        path: str,
        params: dict,
    ) -> dict:
        params = {
            **params,
            "key": self.api_key,
        }

        url = (
            f"{YOUTUBE_API}/{path}"
        )

        for attempt in range(
            1,
            self.max_attempts + 1,
        ):
            try:
                response = await client.get(
                    url,
                    params=params,
                )
            except httpx.RequestError as exc:
                logger.warning(
                    "YouTube network error path=%s attempt=%s/%s error=%r",
                    path,
                    attempt,
                    self.max_attempts,
                    exc,
                )

                if (
                    attempt
                    < self.max_attempts
                ):
                    await asyncio.sleep(
                        0.8
                        * attempt
                    )
                    continue

                raise NetworkUnavailableError(
                    "No pude conectar con YouTube "
                    "después de varios intentos."
                ) from exc

            if response.is_success:
                return response.json()

            if (
                response.status_code
                in _RETRYABLE_STATUS
                and attempt
                < self.max_attempts
            ):
                logger.warning(
                    "YouTube retryable HTTP status=%s path=%s attempt=%s/%s",
                    response.status_code,
                    path,
                    attempt,
                    self.max_attempts,
                )

                retry_after = (
                    response.headers.get(
                        "Retry-After"
                    )
                )

                try:
                    wait_seconds = float(
                        retry_after
                    )
                except (
                    TypeError,
                    ValueError,
                ):
                    wait_seconds = (
                        0.8 * attempt
                    )

                await asyncio.sleep(
                    min(
                        max(
                            wait_seconds,
                            0.2,
                        ),
                        5.0,
                    )
                )
                continue

            _raise_youtube_error(
                response
            )

        raise YouTubeAPIError(
            "YouTube no pudo completar "
            "la solicitud."
        )

    def _query_for_keyword(
        self,
        keyword: str,
        excludes: list[str],
    ) -> str:
        suffix = " ".join(
            f'-"{term}"'
            for term in excludes
            if term.strip()
        )

        return (
            f"{keyword} {suffix}"
            .strip()
        )

    async def _search_keyword(
        self,
        client: httpx.AsyncClient,
        profile: SearchProfile,
        keyword: str,
        *,
        max_results: int,
    ) -> list[str]:
        after = (
            datetime.now(
                timezone.utc
            )
            - timedelta(
                hours=(
                    profile
                    .published_within_hours
                )
            )
        )

        data = await self._get(
            client,
            "search",
            {
                "part": "snippet",
                "type": "video",
                "q": self._query_for_keyword(
                    keyword,
                    profile.exclude_keywords,
                ),
                "publishedAfter": (
                    after.isoformat()
                    .replace(
                        "+00:00",
                        "Z",
                    )
                ),
                "videoDuration": "short",
                "maxResults": min(
                    max_results,
                    50,
                ),
                "order": "relevance",
            },
        )

        return [
            item["id"]["videoId"]
            for item
            in data.get(
                "items",
                [],
            )
            if (
                item.get(
                    "id",
                    {},
                ).get(
                    "videoId"
                )
            )
        ]

    async def _fetch_videos(
        self,
        client: httpx.AsyncClient,
        video_ids: list[str],
    ) -> list[dict]:
        results: list[
            dict
        ] = []

        for chunk in _chunks(
            video_ids
        ):
            data = await self._get(
                client,
                "videos",
                {
                    "part": (
                        "snippet,"
                        "contentDetails,"
                        "statistics"
                    ),
                    "id": ",".join(
                        chunk
                    ),
                },
            )

            results.extend(
                data.get(
                    "items",
                    [],
                )
            )

        return results

    async def _fetch_channels(
        self,
        client: httpx.AsyncClient,
        channel_ids: list[str],
    ) -> dict[
        str,
        int | None,
    ]:
        out: dict[
            str,
            int | None,
        ] = {}

        unique = list(
            dict.fromkeys(
                channel_ids
            )
        )

        for chunk in _chunks(
            unique
        ):
            data = await self._get(
                client,
                "channels",
                {
                    "part": "statistics",
                    "id": ",".join(
                        chunk
                    ),
                },
            )

            for item in data.get(
                "items",
                [],
            ):
                stats = item.get(
                    "statistics",
                    {},
                )

                hidden = stats.get(
                    "hiddenSubscriberCount",
                    False,
                )

                out[item["id"]] = (
                    None
                    if hidden
                    else int(
                        stats.get(
                            "subscriberCount",
                            0,
                        )
                    )
                )

        return out

    async def discover(
        self,
        profile: SearchProfile,
        *,
        limit: int = 50,
    ) -> list[ContentItem]:
        queries = (
            profile.search_queries
            or profile.keywords
        )

        if not queries:
            raise ValueError(
                "El perfil no tiene "
                "search_queries ni keywords."
            )

        queries = queries[
            :
            profile
            .max_search_queries_per_run
        ]

        keyword_count = max(
            len(
                queries
            ),
            1,
        )

        per_keyword = max(
            5,
            min(
                50,
                (
                    limit
                    + keyword_count
                    - 1
                )
                // keyword_count,
            ),
        )

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:
            batches = (
                await asyncio.gather(
                    *[
                        self._search_keyword(
                            client,
                            profile,
                            query,
                            max_results=(
                                per_keyword
                            ),
                        )
                        for query
                        in queries
                    ]
                )
            )

            video_ids = list(
                dict.fromkeys(
                    video_id
                    for batch
                    in batches
                    for video_id
                    in batch
                )
            )

            video_ids = video_ids[
                :
                max(
                    limit * 2,
                    limit,
                )
            ]

            raw_videos = (
                await self._fetch_videos(
                    client,
                    video_ids,
                )
            )

            channel_ids = [
                (
                    video.get(
                        "snippet",
                        {},
                    ).get(
                        "channelId",
                        "",
                    )
                )
                for video
                in raw_videos
                if (
                    video.get(
                        "snippet",
                        {},
                    ).get(
                        "channelId"
                    )
                )
            ]

            subscribers = (
                await self._fetch_channels(
                    client,
                    channel_ids,
                )
            )

        items: list[
            ContentItem
        ] = []

        for raw in raw_videos:
            snippet = raw.get(
                "snippet",
                {},
            )
            stats = raw.get(
                "statistics",
                {},
            )
            details = raw.get(
                "contentDetails",
                {},
            )

            duration = (
                parse_iso8601_duration(
                    details.get(
                        "duration",
                        "",
                    )
                )
            )

            if (
                duration <= 0
                or duration
                > profile
                .max_duration_seconds
            ):
                continue

            views = int(
                stats.get(
                    "viewCount",
                    0,
                )
            )

            if (
                views
                < profile.min_views
            ):
                continue

            channel_id = (
                snippet.get(
                    "channelId",
                    "",
                )
            )

            item = ContentItem(
                platform="youtube",
                external_id=raw["id"],
                url=(
                    "https://www.youtube.com/"
                    f"watch?v={raw['id']}"
                ),
                title=snippet.get(
                    "title",
                    "",
                ),
                description=snippet.get(
                    "description",
                    "",
                ),
                channel_id=(
                    channel_id
                ),
                channel_title=(
                    snippet.get(
                        "channelTitle",
                        "",
                    )
                ),
                published_at=(
                    datetime.fromisoformat(
                        snippet[
                            "publishedAt"
                        ].replace(
                            "Z",
                            "+00:00",
                        )
                    )
                ),
                duration_seconds=(
                    duration
                ),
                views=views,
                likes=int(
                    stats.get(
                        "likeCount",
                        0,
                    )
                ),
                comments=int(
                    stats.get(
                        "commentCount",
                        0,
                    )
                ),
                channel_subscribers=(
                    subscribers.get(
                        channel_id
                    )
                ),
            )

            items.append(
                item
            )

        return sorted(
            items,
            key=lambda item:
                item.views_per_hour,
            reverse=True,
        )[:limit]

    async def refresh_metrics(
        self,
        items: list[ContentItem],
    ) -> list[ContentItem]:
        """
        Actualiza views/likes/comments de IDs ya conocidos.
        No usa search.list.
        """
        if not items:
            return []

        stats_by_id: dict[
            str,
            dict,
        ] = {}

        video_ids = [
            item.external_id
            for item in items
        ]

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:
            for chunk in _chunks(
                video_ids
            ):
                data = await self._get(
                    client,
                    "videos",
                    {
                        "part": "statistics",
                        "id": ",".join(
                            chunk
                        ),
                    },
                )

                for raw in data.get(
                    "items",
                    [],
                ):
                    stats_by_id[
                        raw["id"]
                    ] = raw.get(
                        "statistics",
                        {},
                    )

        refreshed: list[
            ContentItem
        ] = []

        for item in items:
            stats = stats_by_id.get(
                item.external_id
            )

            if stats is None:
                continue

            refreshed.append(
                item.model_copy(
                    update={
                        "views": int(
                            stats.get(
                                "viewCount",
                                item.views,
                            )
                        ),
                        "likes": int(
                            stats.get(
                                "likeCount",
                                item.likes,
                            )
                        ),
                        "comments": int(
                            stats.get(
                                "commentCount",
                                item.comments,
                            )
                        ),
                    }
                )
            )

        return refreshed
