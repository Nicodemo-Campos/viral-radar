from __future__ import annotations

from app.ai.factory import create_ai_provider
from app.config import Settings
from app.platforms.youtube import YouTubeProvider
from app.profiles.loader import load_profile
from app.services.discovery import DiscoveryService
from app.storage.sqlite import SQLiteRepository


async def analyze_cache(
    profile_name: str,
    *,
    limit: int,
    use_llm: bool,
    force_llm: bool = False,
):
    settings = Settings.from_env()
    profile = load_profile(
        profile_name
    )

    platform = YouTubeProvider(
        settings.youtube_api_key
    )

    repository = SQLiteRepository(
        settings.db_path
    )

    llm = (
        create_ai_provider(
            settings
        )
        if use_llm
        else None
    )

    service = DiscoveryService(
        platform=platform,
        repository=repository,
        llm=llm,
    )

    try:
        return await service.run(
            profile,
            limit=limit,
            use_llm=use_llm,
            refresh=False,
            force_llm=(
                force_llm
                if use_llm
                else False
            ),
        )
    finally:
        repository.close()


async def refresh_discovery(
    profile_name: str,
    *,
    limit: int,
    use_llm: bool,
    force_llm: bool = False,
):
    settings = Settings.from_env()
    profile = load_profile(
        profile_name
    )

    platform = YouTubeProvider(
        settings.youtube_api_key
    )

    repository = SQLiteRepository(
        settings.db_path
    )

    llm = (
        create_ai_provider(
            settings
        )
        if use_llm
        else None
    )

    service = DiscoveryService(
        platform=platform,
        repository=repository,
        llm=llm,
    )

    try:
        return await service.run(
            profile,
            limit=limit,
            use_llm=use_llm,
            refresh=True,
            force_llm=(
                force_llm
                if use_llm
                else False
            ),
        )
    finally:
        repository.close()


async def update_metrics(
    profile_name: str,
    *,
    limit: int,
):
    settings = Settings.from_env()
    profile = load_profile(
        profile_name
    )

    platform = YouTubeProvider(
        settings.youtube_api_key
    )

    repository = SQLiteRepository(
        settings.db_path
    )

    service = DiscoveryService(
        platform=platform,
        repository=repository,
        llm=None,
    )

    try:
        return await service.update_metrics(
            profile,
            limit=limit,
        )
    finally:
        repository.close()
