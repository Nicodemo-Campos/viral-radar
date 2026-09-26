from __future__ import annotations

from app.ai.base import AIProvider


class LLMProvider(AIProvider):
    """
    Alias de compatibilidad.

    Los providers existentes que heredan de LLMProvider siguen funcionando,
    pero el núcleo nuevo depende de AIProvider.
    """

    pass
