# Viral Radar — V0

Motor modular para descubrir contenido short-form con señales de viralidad y filtrarlo según perfiles temáticos.

## Qué hace esta V0

1. Carga un perfil YAML (`programming`, `drawing`, etc.).
2. Busca candidatos con YouTube Data API.
3. Obtiene estadísticas y datos del canal en lotes.
4. Filtra videos por duración (por defecto <= 180 s).
5. Calcula un `Viral Score` heurístico de 0 a 100.
6. Opcionalmente pregunta a Ollama qué tan relevante es cada video para el perfil.
7. Calcula un `Opportunity Score`.
8. Guarda videos, snapshots de métricas y análisis en SQLite.

## Filosofía

- `Viral Score`: independiente del nicho.
- `Niche Score`: independiente de la viralidad.
- `Opportunity Score`: combinación de ambos.
- `Channel Fit Score`: reservado para una fase posterior, cuando existan datos de tus propios canales.
- YouTube es un proveedor. El núcleo no depende de YouTube.

## Importante sobre Shorts

La API de búsqueda de YouTube permite `videoDuration=short`, pero eso significa **menos de 4 minutos**, no "Short" como tipo formal. Esta V0 vuelve a filtrar por duración real y usa `max_duration_seconds: 180`.

Aun así, un video horizontal de menos de 3 minutos podría entrar como candidato porque la Data API pública no expone una bandera universal `isShort`.

## Instalación

```bash
python -m venv .venv
```

Linux/macOS:

```bash
source .venv/bin/activate
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Instalar:

```bash
pip install -e .
```

Copiar configuración:

```bash
cp .env.example .env
```

En Windows:

```powershell
Copy-Item .env.example .env
```

Edita `.env` y coloca tu `YOUTUBE_API_KEY`.

## Comandos

Ver perfiles:

```bash
python -m app.main profiles
```

Buscar programación sin LLM:

```bash
python -m app.main search programming --limit 30
```

Buscar y además analizar los mejores candidatos con Ollama:

```bash
python -m app.main search programming --limit 30 --with-llm
```

Otro perfil:

```bash
python -m app.main search drawing --limit 30 --with-llm
```

## Añadir un nicho nuevo

Crea, por ejemplo:

`profiles/history.yaml`

```yaml
name: history
description: >
  Historia, arqueología, civilizaciones antiguas y curiosidades históricas.

keywords:
  - history
  - ancient history
  - archaeology
  - roman empire

exclude_keywords:
  - alternate history game

languages:
  - en
  - es

published_within_hours: 168
max_duration_seconds: 180
min_views: 3000
viral_score_min: 55
niche_score_min: 70
llm_candidate_limit: 15
```

No hay que modificar Python.

## Próximas fases

- Snapshots automáticos y cálculo de aceleración real.
- Baselines por canal/nicho para detectar outliers con mayor precisión.
- FastAPI.
- Dashboard.
- YouTube Analytics de tus propios canales.
- `Channel Fit Score`.
- Integración Open WebUI / MCP.
- Otros `PlatformProvider`.
