from __future__ import annotations

import hashlib
import inspect
import json
import sys

from app.domain.models import ContentItem


CACHE_SCHEMA_VERSION = "1"


def _stable_hash(payload) -> str:
    raw = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")

    return hashlib.sha256(raw).hexdigest()


def llm_fingerprint(llm) -> str:
    """
    Cambia automáticamente cuando cambia:
    - proveedor/clase
    - código del módulo (incluido el prompt)
    - modelo de Ollama

    Así no hace falta tocar manualmente una versión del prompt.
    """
    target = getattr(
        llm,
        "fingerprint_target",
        llm,
    )

    cls = type(target)

    module_name = cls.__module__
    module = sys.modules.get(module_name)

    try:
        source = (
            inspect.getsource(module)
            if module is not None
            else inspect.getsource(cls)
        )
    except (OSError, TypeError):
        source = (
            f"{module_name}.{cls.__qualname__}"
        )

    model = None

    for attr in (
        "model",
        "model_name",
        "ollama_model",
        "model_path",
        "_model",
    ):
        value = getattr(
            target,
            attr,
            None,
        )

        if value:
            model = str(value)
            break

    return _stable_hash(
        {
            "schema": CACHE_SCHEMA_VERSION,
            "provider": (
                f"{module_name}."
                f"{cls.__qualname__}"
            ),
            "model": model,
            "module_source": source,
        }
    )


def profile_fingerprint(profile) -> str:
    """
    Si cambia el YAML/perfil, se invalida el análisis cacheado.

    Es intencionalmente conservador:
    si cambia cualquier campo del perfil, preferimos reanalizar.
    """
    if hasattr(
        profile,
        "model_dump",
    ):
        payload = profile.model_dump(
            mode="json"
        )
    else:
        payload = vars(profile)

    return _stable_hash(
        {
            "schema": CACHE_SCHEMA_VERSION,
            "profile": payload,
        }
    )


def content_fingerprint(
    item: ContentItem,
) -> str:
    """
    Si YouTube cambia título/description/canal, no reutilizamos
    un análisis semántico viejo.
    """
    return _stable_hash(
        {
            "schema": CACHE_SCHEMA_VERSION,
            "title": item.title,
            "description": item.description,
            "channel_title": (
                item.channel_title
            ),
            "duration_seconds": (
                item.duration_seconds
            ),
        }
    )
