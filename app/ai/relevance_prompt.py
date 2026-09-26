from __future__ import annotations

from app.domain.models import ContentItem
from app.profiles.models import SearchProfile


def build_embedded_relevance_prompt(
    item: ContentItem,
    profile: SearchProfile,
) -> str:
    signals = (
        profile.topic_signals
        or profile.keywords
    )

    return f"""
/no_think

Eres un clasificador MUY ESTRICTO para Viral Radar.

Decide si el contenido pertenece REALMENTE al nicho.
NO evalúes viralidad.
NO premies coincidencias accidentales de keywords.

PERFIL
Nombre: {profile.name}
Descripción: {profile.description}
Señales: {", ".join(signals) or "ninguna"}
Exclusiones: {", ".join(profile.exclude_keywords) or "ninguna"}

CONTENIDO
Título: {item.title}
Canal: {item.channel_title}
Descripción: {item.description[:2500]}

REGLAS
- Primero decide is_relevant por el significado real.
- Una keyword o hashtag aislado no basta.
- Si is_relevant=false: niche_score entre 0 y 39.
- Si is_relevant=true: rejection_reason debe ser "".
- Python programación != serpiente.
- "code" de programación != cheat code de videojuegos.

ESCALA niche_score
0: sin relación
50: parcial
70: relevante
85: muy relevante
100: encaje casi perfecto

RESPUESTA
Devuelve SOLO el objeto JSON solicitado por el schema.
Sé breve:
- topic/subtopic: pocas palabras
- why_relevant/rejection_reason/detected_meaning: una frase corta
- keywords: máximo 8
""".strip()
