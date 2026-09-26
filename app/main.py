from __future__ import annotations

import argparse
import asyncio
import sys

from rich.console import Console
from rich.table import Table

from app.diagnostics import configure_logging

from app.config import Settings
from app.llm.ollama import OllamaProvider
from app.platforms.youtube import YouTubeProvider
from app.profiles.loader import list_profiles, load_profile
from app.services.discovery import DiscoveryService
from app.storage.sqlite import SQLiteRepository

console = Console()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="viral-radar", description="Descubridor modular de contenido con señales de viralidad.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("profiles", help="Lista perfiles disponibles.")

    search = sub.add_parser("search", help="Usa cache local por defecto. Agrega --refresh para consultar YouTube.")
    search.add_argument("profile")
    search.add_argument("--limit", type=int, default=30)
    search.add_argument("--with-llm", action="store_true")
    search.add_argument("--refresh", action="store_true")
    search.add_argument(
        "--force-llm",
        action="store_true",
        help="Ignora el caché semántico y fuerza un nuevo análisis Ollama.",
    )

    metrics = sub.add_parser("update-metrics", help="Actualiza métricas de videos conocidos sin buscarlos de nuevo.")
    metrics.add_argument("profile")
    metrics.add_argument("--limit", type=int, default=100)
    return parser


def _state_label(state: str) -> str:
    return {
        "rising": "🚀 Rising",
        "stable": "→ Stable",
        "slowing": "↓ Slowing",
        "warming_up": "… Warm-up",
    }.get(state, state)


def _real_velocity(result) -> str:
    if result.trend is None or result.trend.real_views_per_hour is None:
        return "-"
    return f"{result.trend.real_views_per_hour:,.0f}"


def _acceleration(result) -> str:
    if result.trend is None or result.trend.acceleration_pct is None:
        return "-"
    return f"{result.trend.acceleration_pct:+.0f}%"


def _confidence(result) -> str:
    if result.trend is None:
        return "-"
    return f"{result.trend.confidence * 100:.0f}%"


def _build_results_table(*, title: str, results: list, with_llm: bool) -> Table:
    table = Table(title=title)
    table.add_column("#", justify="right")
    table.add_column("Base", justify="right")
    table.add_column("Viral", justify="right")
    table.add_column("Real v/h", justify="right")
    table.add_column("Accel", justify="right")
    table.add_column("Conf", justify="right")
    table.add_column("Estado")

    if with_llm:
        table.add_column("Nicho", justify="right")
        table.add_column("Oportunidad", justify="right")

    table.add_column("Views", justify="right")
    table.add_column("Prom v/h", justify="right")
    table.add_column("Canal")
    table.add_column("Título")

    for i, result in enumerate(results[:25], start=1):
        trend_state = result.trend.state if result.trend else "warming_up"
        row = [
            str(i),
            f"{result.viral.viral_score:.1f}",
            f"{result.effective_viral_score:.1f}",
            _real_velocity(result),
            _acceleration(result),
            _confidence(result),
            _state_label(trend_state),
        ]

        if with_llm:
            row.extend([
                str(result.relevance.niche_score if result.relevance else "-"),
                f"{result.opportunity_score:.1f}" if result.opportunity_score is not None else "-",
            ])

        row.extend([
            f"{result.item.views:,}",
            f"{result.item.views_per_hour:,.0f}",
            result.item.channel_title[:24],
            result.item.title[:70],
        ])
        table.add_row(*row)

    return table


async def _run_search(
    profile_name: str,
    limit: int,
    with_llm: bool,
    refresh: bool,
    force_llm: bool,
) -> int:
    settings = Settings.from_env()
    profile = load_profile(profile_name)
    platform = YouTubeProvider(settings.youtube_api_key)
    repository = SQLiteRepository(settings.db_path)
    llm = OllamaProvider(settings.ollama_base_url, settings.ollama_model) if with_llm else None
    service = DiscoveryService(platform=platform, repository=repository, llm=llm)

    mode = "YouTube + cache" if refresh else "cache local"
    console.print(f"[cyan]Modo:[/cyan] {mode}")

    if refresh:
        queries = profile.search_queries or profile.keywords
        query_count = min(len(queries), profile.max_search_queries_per_run)
        console.print(f"[yellow]Este refresh usará como máximo {query_count} consultas de descubrimiento.[/yellow]")

    try:
        results = await service.run(
            profile,
            limit=max(1, min(limit, 100)),
            use_llm=with_llm,
            refresh=refresh,
            force_llm=(force_llm and with_llm),
        )
    finally:
        repository.close()

    console.print(_build_results_table(title=f"Viral Radar · {profile.name} · {mode}", results=results, with_llm=with_llm))
    if not results:
        console.print("[yellow]No hay resultados útiles para mostrar.[/yellow]")
    return 0


async def _run_update_metrics(profile_name: str, limit: int) -> int:
    settings = Settings.from_env()
    profile = load_profile(profile_name)
    platform = YouTubeProvider(settings.youtube_api_key)
    repository = SQLiteRepository(settings.db_path)
    service = DiscoveryService(platform=platform, repository=repository, llm=None)

    console.print("[cyan]Actualizando métricas de videos conocidos...[/cyan]")
    console.print("[green]Este comando NO usa search.list.[/green]")

    try:
        results = await service.update_metrics(profile, limit=max(1, min(limit, 500)))
    finally:
        repository.close()

    console.print(_build_results_table(title=f"Viral Radar · {profile.name} · metric update", results=results, with_llm=False))
    if not results:
        console.print("[yellow]No hay candidatos guardados para actualizar.[/yellow]")
    else:
        console.print("\n[dim]Base = score histórico. Viral = Live Viral Score. Conf reduce el efecto de snapshots demasiado cercanos.[/dim]")
    return 0


def main() -> int:
    configure_logging()

    args = _build_parser().parse_args()
    if args.command == "profiles":
        profiles = list_profiles()
        if not profiles:
            console.print("[yellow]No hay perfiles en ./profiles[/yellow]")
            return 0
        console.print("\n".join(f"• {name}" for name in profiles))
        return 0

    if args.command == "search":
        return asyncio.run(
            _run_search(
                args.profile,
                args.limit,
                args.with_llm,
                args.refresh,
                args.force_llm,
            )
        )

    if args.command == "update-metrics":
        return asyncio.run(_run_update_metrics(args.profile, args.limit))

    return 1


if __name__ == "__main__":
    sys.exit(main())
