from __future__ import annotations

import json

import httpx

from app.domain.models import ContentItem, RelevanceAnalysis
from app.llm.base import LLMProvider
from app.profiles.models import SearchProfile


class OllamaProvider(LLMProvider):
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = 120.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    async def analyze_relevance(
        self,
        item: ContentItem,
        profile: SearchProfile,
    ) -> RelevanceAnalysis:
        schema = RelevanceAnalysis.model_json_schema()

        prompt = f"""
Eres un clasificador MUY ESTRICTO para un sistema de investigación
de contenido de YouTube.

PERFIL OBJETIVO:
Nombre: {profile.name}
Descripción: {profile.description}

TEMAS DE INTERÉS:
{", ".join(profile.topic_signals or profile.keywords)}

CONTENIDO:
Título: {item.title}
Descripción:
{item.description[:3500]}

Canal:
{item.channel_title}

Tu tarea es determinar si este contenido sería genuinamente relevante
para una persona interesada en el perfil objetivo.

IMPORTANTE:

No clasifiques como relevante un video únicamente porque contiene
una keyword.

Debes interpretar el SIGNIFICADO del contenido.

Ejemplos para un perfil de programación:

"Python tutorial for beginners"
→ relevante

"Python automation project"
→ relevante

"Carrying a giant python"
→ NO relevante
Python aquí significa el animal.

"Cheat codes for GTA"
→ NO relevante
La palabra "code" no significa programación.

"Roblox free hack codes"
→ NO relevante

"Open source developer tools"
→ relevante

"Software engineering interview"
→ relevante

"JavaScript programming tutorial"
→ relevante

"JavaScript in a flight controller"
→ relevante solamente si realmente trata sobre
software/programación, no porque aparezca la palabra JavaScript.

"satisfying balls animation #coding"
→ relevante solamente si el contenido trata genuinamente
sobre cómo fue programado.

REGLAS:

PRIMERA DECISIÓN:

Antes de asignar niche_score debes decidir is_relevant.

is_relevant=true solamente si el tema PRINCIPAL del contenido
es realmente relevante para el perfil.

La presencia de una keyword, hashtag o palabra ambigua NO es
suficiente.

Si is_relevant=false:
- niche_score debe estar entre 0 y 39
- explica brevemente rejection_reason

Si is_relevant=true:
- rejection_reason debe ser ""

is_relevant=false:
niche_score debe ser 0-39.

Relación débil o tangencial:
40-59.

Contenido genuinamente relacionado:
60-79.

Muy relevante:
80-94.

Encaje excepcional con el perfil:
95-100.

No premies keywords, hashtags o nombres ambiguos sin contexto.

Si existen señales claras de gaming cheats, códigos promocionales,
animales llamados Python, contenido satisfying sin explicación técnica,
memes genéricos o temas ajenos al desarrollo de software,
debes marcarlo como no relevante.

Tu trabajo NO es evaluar viralidad.
Sólo relevancia temática.

Devuelve únicamente datos que cumplan este JSON Schema:

{json.dumps(schema, ensure_ascii=False)}
""".strip()

        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "format": schema,
            "options": {"temperature": 0.1},
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/api/chat",
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        content = data["message"]["content"]
        return RelevanceAnalysis.model_validate_json(content)
