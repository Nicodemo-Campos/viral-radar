from __future__ import annotations


class ViralRadarError(RuntimeError):
    """Error esperado de la aplicación, apto para mostrar al usuario."""


class NetworkUnavailableError(ViralRadarError):
    pass


class YouTubeAPIError(ViralRadarError):
    pass


class YouTubeQuotaError(YouTubeAPIError):
    pass


class YouTubeAuthError(YouTubeAPIError):
    pass


class AIUnavailableError(ViralRadarError):
    pass


class DatabaseIntegrityError(ViralRadarError):
    pass


def friendly_error_from_traceback(
    traceback_text: str,
) -> tuple[str, str]:
    """
    Convierte tracebacks técnicos en mensajes cortos para la GUI.
    El traceback completo sigue disponible en "Detalles".
    """
    text = traceback_text or ""
    lower = text.lower()

    if "youtubequotaerror" in lower:
        return (
            "Cuota de YouTube",
            "YouTube rechazó la operación por cuota o límite temporal. "
            "No se perdió ningún dato local. Puedes volver a intentarlo "
            "cuando la cuota se renueve.",
        )

    if "youtubeautherror" in lower:
        return (
            "API de YouTube",
            "La API key de YouTube no es válida, está restringida de forma "
            "incompatible o YouTube Data API v3 no está habilitada. "
            "Revísala en ⚙ Configuración.",
        )

    if "networkunavailableerror" in lower:
        return (
            "Conexión de red",
            "No pude comunicarme con el servicio remoto después de varios "
            "intentos. Revisa Internet y vuelve a intentarlo.",
        )

    if "aiunavailableerror" in lower:
        return (
            "Motor de IA",
            "El motor de IA no pudo completar el análisis. "
            "Si usas IA integrada, revisa GGUF/llama-server; "
            "si usas Ollama, comprueba que esté abierto y que "
            "el modelo configurado exista. Puedes ver los detalles "
            "y llama-server.log desde 🩺 Diagnóstico.",
        )

    if (
        "databaseintegrityerror" in lower
        or "database disk image is malformed" in lower
    ):
        return (
            "Base de datos",
            "SQLite detectó un problema de integridad. No borres viral.db. "
            "Abre 🩺 Diagnóstico y crea/revisa un backup antes de continuar.",
        )

    if "database is locked" in lower:
        return (
            "Base de datos ocupada",
            "SQLite está siendo usada por otro proceso. Cierra otras instancias "
            "de Viral Radar y vuelve a intentarlo.",
        )

    if "no such table" in lower or "no such column" in lower:
        return (
            "Migración de base de datos",
            "La estructura de SQLite no coincide con esta versión. "
            "Viral Radar intentará migrarla al iniciar; revisa 🩺 Diagnóstico "
            "si el problema continúa.",
        )

    if "connection refused" in lower and "11434" in lower:
        return (
            "Ollama no disponible",
            "No pude conectar con Ollama en el puerto configurado. "
            "Inicia Ollama o cambia la URL en ⚙ Configuración.",
        )

    last_line = (
        text.strip().splitlines()[-1]
        if text.strip()
        else "Error desconocido"
    )

    # Evita mostrar un traceback enorme como mensaje principal.
    if len(last_line) > 220:
        last_line = last_line[:217] + "..."

    return (
        "Error",
        last_line,
    )
