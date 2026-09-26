from __future__ import annotations

from abc import ABC, abstractmethod

from app.domain.models import ContentItem
from app.profiles.models import SearchProfile


class PlatformProvider(ABC):
    @abstractmethod
    async def discover(
        self,
        profile: SearchProfile,
        *,
        limit: int = 50,
    ) -> list[ContentItem]:
        raise NotImplementedError

    @abstractmethod
    async def refresh_metrics(
        self,
        items: list[ContentItem],
    ) -> list[ContentItem]:
        """Actualiza métricas de contenidos ya conocidos sin descubrir otros."""
        raise NotImplementedError
