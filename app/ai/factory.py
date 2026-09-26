from __future__ import annotations

from app.ai.base import AIProvider
from app.ai.resilient import ResilientAIProvider
from app.config import Settings


def create_ai_provider(settings: Settings) -> AIProvider:
    provider = settings.ai_provider.strip().lower()

    if provider == "ollama":
        from app.ai.llama_runtime import stop_global_runtime
        stop_global_runtime()

        from app.llm.ollama import OllamaProvider

        raw = OllamaProvider(
            settings.ollama_base_url,
            settings.ollama_model,
        )
        return ResilientAIProvider(raw, max_attempts=2)

    if provider == "embedded":
        from app.ai.embedded import EmbeddedAIProvider

        raw = EmbeddedAIProvider(settings)
        return ResilientAIProvider(raw, max_attempts=2)

    raise ValueError(f"Motor de IA desconocido: {provider!r}")


def ai_provider_display_name(provider: str) -> str:
    return {
        "ollama": "Ollama externo",
        "embedded": "IA integrada (GGUF)",
    }.get(provider, provider)
