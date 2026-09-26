from __future__ import annotations

from abc import ABC, abstractmethod

from app.domain.models import (
    ContentItem,
    RelevanceAnalysis,
)
from app.profiles.models import SearchProfile


class AIProvider(ABC):
    """Contrato común para Ollama hoy y GGUF integrado en el futuro."""

    @abstractmethod
    async def analyze_relevance(
        self,
        item: ContentItem,
        profile: SearchProfile,
    ) -> RelevanceAnalysis:
        raise NotImplementedError
