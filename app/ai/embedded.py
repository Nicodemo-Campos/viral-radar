from __future__ import annotations

import asyncio
import json
import logging

import httpx

from app.ai.base import AIProvider
from app.ai.llama_runtime import (
    EmbeddedRuntimeConfig,
    embedded_model_identity,
    get_global_manager,
)
from app.ai.relevance_prompt import build_embedded_relevance_prompt
from app.config import Settings
from app.domain.models import ContentItem, RelevanceAnalysis
from app.errors import AIUnavailableError
from app.profiles.models import SearchProfile


logger = logging.getLogger(__name__)


def _compact_relevance_schema() -> dict:
    short_string = {
        "type": "string",
        "maxLength": 180,
    }

    medium_string = {
        "type": "string",
        "maxLength": 320,
    }

    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "is_relevant": {
                "type": "boolean",
            },
            "niche_score": {
                "type": "integer",
                "minimum": 0,
                "maximum": 100,
            },
            "topic": short_string,
            "subtopic": short_string,
            "content_format": short_string,
            "hook_type": short_string,
            "why_relevant": medium_string,
            "rejection_reason": medium_string,
            "detected_meaning": medium_string,
            "keywords": {
                "type": "array",
                "maxItems": 8,
                "items": {
                    "type": "string",
                    "maxLength": 60,
                },
            },
        },
        "required": [
            "is_relevant",
            "niche_score",
            "topic",
            "subtopic",
            "content_format",
            "hook_type",
            "why_relevant",
            "rejection_reason",
            "detected_meaning",
            "keywords",
        ],
    }


def _extract_json_object(content: str) -> str:
    text = (content or "").strip()

    if not text:
        raise ValueError(
            "Respuesta vacía del modelo."
        )

    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")

    if start >= 0 and end > start:
        candidate = text[start : end + 1]
        json.loads(candidate)
        return candidate

    raise ValueError(
        "No encontré un objeto JSON completo "
        "en la respuesta del modelo."
    )


class EmbeddedAIProvider(AIProvider):
    source_name = "embedded"

    def __init__(self, settings: Settings):
        self.config = EmbeddedRuntimeConfig.from_settings(settings)
        self.manager = get_global_manager(self.config)

        self.model = (
            "gguf:"
            + embedded_model_identity(
                self.config.model_path
            )
        )
        self.model_path = str(
            self.config.model_path
        )
        self.timeout = 180.0

    async def _base_url(self) -> str:
        return await asyncio.to_thread(
            self.manager.ensure_started
        )

    def _payload(
        self,
        *,
        prompt: str,
        schema: dict,
        max_tokens: int,
    ) -> dict:
        return {
            "model": self.config.model_path.name,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            "temperature": 0.0,
            "top_p": 0.9,
            "max_tokens": max_tokens,
            "stream": False,
            "response_format": {
                "type": "json_object",
            },
            "json_schema": schema,
            "chat_template_kwargs": {
                "enable_thinking": False,
            },
        }

    async def analyze_relevance(
        self,
        item: ContentItem,
        profile: SearchProfile,
    ) -> RelevanceAnalysis:
        base_url = await self._base_url()
        schema = _compact_relevance_schema()
        prompt = build_embedded_relevance_prompt(
            item,
            profile,
        )

        budgets = (
            900,
            1400,
            1800,
        )

        last_error: Exception | None = None
        last_finish_reason = ""
        last_preview = ""

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:
            for attempt, max_tokens in enumerate(
                budgets,
                start=1,
            ):
                payload = self._payload(
                    prompt=prompt,
                    schema=schema,
                    max_tokens=max_tokens,
                )

                try:
                    response = await client.post(
                        base_url
                        + "/v1/chat/completions",
                        json=payload,
                    )
                    response.raise_for_status()
                    data = response.json()

                    choice = data["choices"][0]
                    last_finish_reason = str(
                        choice.get(
                            "finish_reason",
                            "",
                        )
                    )

                    content = (
                        choice["message"]
                        .get(
                            "content",
                            "",
                        )
                    )

                    last_preview = (
                        content[-240:]
                        if content
                        else ""
                    )

                    clean_json = _extract_json_object(
                        content
                    )

                    analysis = (
                        RelevanceAnalysis
                        .model_validate_json(
                            clean_json
                        )
                    )

                    if (
                        not analysis.is_relevant
                        and analysis.niche_score > 39
                    ):
                        analysis = (
                            analysis.model_copy(
                                update={
                                    "niche_score": 39,
                                }
                            )
                        )

                    if (
                        analysis.is_relevant
                        and analysis.rejection_reason
                    ):
                        analysis = (
                            analysis.model_copy(
                                update={
                                    "rejection_reason": "",
                                }
                            )
                        )

                    if attempt > 1:
                        logger.info(
                            "Embedded relevance recovered after retry "
                            "attempt=%s title=%r",
                            attempt,
                            item.title,
                        )

                    return analysis

                except (
                    httpx.HTTPStatusError,
                    KeyError,
                    ValueError,
                ) as exc:
                    last_error = exc

                    logger.warning(
                        "Embedded relevance attempt failed "
                        "attempt=%s/%s finish_reason=%r "
                        "title=%r tail=%r error=%r",
                        attempt,
                        len(budgets),
                        last_finish_reason,
                        item.title,
                        last_preview,
                        exc,
                    )

                    if attempt < len(budgets):
                        await asyncio.sleep(
                            0.15
                        )

        detail = (
            f" finish_reason={last_finish_reason!r}."
            if last_finish_reason
            else ""
        )

        raise AIUnavailableError(
            "La IA integrada respondió, pero el JSON quedó inválido "
            "incluso después de reintentarlo."
            + detail
            + " Revisa llama-server.log si vuelve a ocurrir."
        ) from last_error
