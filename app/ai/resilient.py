from __future__ import annotations

import asyncio
import logging

import httpx

from app.ai.base import AIProvider
from app.domain.models import (
    ContentItem,
    RelevanceAnalysis,
)
from app.errors import (
    AIUnavailableError,
    NetworkUnavailableError,
)
from app.profiles.models import SearchProfile


logger = logging.getLogger(__name__)


class ResilientAIProvider(AIProvider):
    """
    Agrega retries y errores claros sin tocar el prompt/proveedor interno.

    fingerprint_target hace que el caché inteligente siga calculando
    el fingerprint sobre OllamaProvider y su prompt real.
    """

    def __init__(
        self,
        inner: AIProvider,
        *,
        max_attempts: int = 2,
    ):
        self.inner = inner
        self.fingerprint_target = inner
        self.source_name = getattr(
            inner,
            "source_name",
            "ollama",
        )
        self.max_attempts = max(
            1,
            max_attempts,
        )

    async def analyze_relevance(
        self,
        item: ContentItem,
        profile: SearchProfile,
    ) -> RelevanceAnalysis:
        last_exc: Exception | None = None

        for attempt in range(
            1,
            self.max_attempts + 1,
        ):
            try:
                return await self.inner.analyze_relevance(
                    item,
                    profile,
                )

            except httpx.RequestError as exc:
                last_exc = exc
                logger.warning(
                    "AI request failed attempt=%s/%s error=%r",
                    attempt,
                    self.max_attempts,
                    exc,
                )

                if attempt < self.max_attempts:
                    await asyncio.sleep(
                        1.0 * attempt
                    )
                    continue

                raise NetworkUnavailableError(
                    "No pude conectar con el motor de IA después de "
                    f"{self.max_attempts} intentos."
                ) from exc

            except httpx.HTTPStatusError as exc:
                last_exc = exc
                status = exc.response.status_code

                logger.warning(
                    "AI HTTP error attempt=%s/%s status=%s",
                    attempt,
                    self.max_attempts,
                    status,
                )

                if (
                    status >= 500
                    and attempt < self.max_attempts
                ):
                    await asyncio.sleep(
                        1.0 * attempt
                    )
                    continue

                if status == 404:
                    raise AIUnavailableError(
                        "Ollama respondió 404. El modelo configurado puede "
                        "no existir o el endpoint no está disponible."
                    ) from exc

                raise AIUnavailableError(
                    f"El motor de IA respondió HTTP {status}."
                ) from exc

            except (
                KeyError,
                ValueError,
            ) as exc:
                # Incluye respuestas inválidas / JSON que no cumple schema.
                raise AIUnavailableError(
                    "El motor de IA respondió, pero el resultado no pudo "
                    "validarse con el esquema esperado."
                ) from exc

        raise AIUnavailableError(
            "El motor de IA no pudo completar el análisis."
        ) from last_exc
