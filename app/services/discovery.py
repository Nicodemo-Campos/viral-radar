from __future__ import annotations

from app.domain.models import RankedContent
from app.ai.base import AIProvider
from app.llm.cache import (
    content_fingerprint,
    llm_fingerprint,
    profile_fingerprint,
)
from app.platforms.base import PlatformProvider
from app.profiles.models import SearchProfile
from app.scoring.live import calculate_live_viral_score
from app.scoring.opportunity import calculate_opportunity_score
from app.scoring.trend import calculate_trend_metrics
from app.scoring.viral import calculate_viral_score
from app.storage.sqlite import SQLiteRepository


class DiscoveryService:
    def __init__(
        self,
        platform: PlatformProvider,
        repository: SQLiteRepository,
        llm: AIProvider | None = None,
    ):
        self.platform = platform
        self.repository = repository
        self.llm = llm

    def _attach_live_metrics(
        self,
        result: RankedContent,
    ) -> None:
        snapshots = (
            self.repository.get_recent_snapshots(
                result.item.platform,
                result.item.external_id,
                limit=3,
            )
        )

        result.trend = (
            calculate_trend_metrics(
                snapshots
            )
        )

        result.live_viral_score = (
            calculate_live_viral_score(
                result.viral.viral_score,
                result.trend,
            )
        )

    async def run(
        self,
        profile: SearchProfile,
        *,
        limit: int = 30,
        use_llm: bool = False,
        refresh: bool = False,
        force_llm: bool = False,
    ) -> list[RankedContent]:
        if refresh:
            items = await self.platform.discover(
                profile,
                limit=limit,
            )

            for item in items:
                viral = calculate_viral_score(
                    item
                )

                self.repository.save_video(
                    item
                )
                self.repository.save_snapshot(
                    item,
                    viral,
                )
                self.repository.save_candidate(
                    profile.name,
                    item,
                )
        else:
            items = (
                self.repository.load_cached_candidates(
                    profile.name,
                    published_within_hours=(
                        profile.published_within_hours
                    ),
                    limit=limit,
                )
            )

        ranked: list[
            RankedContent
        ] = []

        for item in items:
            viral = calculate_viral_score(
                item
            )

            if (
                viral.viral_score
                >= profile.viral_score_min
            ):
                result = RankedContent(
                    item=item,
                    viral=viral,
                )

                self._attach_live_metrics(
                    result
                )

                ranked.append(
                    result
                )

        ranked.sort(
            key=lambda x:
                x.effective_viral_score,
            reverse=True,
        )

        if use_llm:
            if self.llm is None:
                raise RuntimeError(
                    "Se pidió LLM pero no "
                    "se configuró un proveedor."
                )

            candidates = ranked[
                : profile.llm_candidate_limit
            ]

            approved: list[
                RankedContent
            ] = []

            # Estos dos fingerprints se calculan una vez por ejecución.
            current_llm_fingerprint = (
                llm_fingerprint(
                    self.llm
                )
            )

            current_profile_fingerprint = (
                profile_fingerprint(
                    profile
                )
            )

            for result in candidates:
                item_content_fingerprint = (
                    content_fingerprint(
                        result.item
                    )
                )

                relevance = None

                if not force_llm:
                    relevance = (
                        self.repository.load_cached_relevance(
                            result.item,
                            profile.name,
                            llm_fingerprint=(
                                current_llm_fingerprint
                            ),
                            profile_fingerprint=(
                                current_profile_fingerprint
                            ),
                            content_fingerprint=(
                                item_content_fingerprint
                            ),
                        )
                    )

                if relevance is not None:
                    result.relevance_source = (
                        "cache"
                    )
                else:
                    relevance = (
                        await self.llm.analyze_relevance(
                            result.item,
                            profile,
                        )
                    )

                    result.relevance_source = (
                        getattr(
                            self.llm,
                            "source_name",
                            "ollama",
                        )
                    )

                    # Cache semántico: guarda únicamente relevancia.
                    # Opportunity se recalcula siempre porque Viral cambia.
                    self.repository.save_cached_relevance(
                        result.item,
                        profile.name,
                        relevance,
                        llm_fingerprint=(
                            current_llm_fingerprint
                        ),
                        profile_fingerprint=(
                            current_profile_fingerprint
                        ),
                        content_fingerprint=(
                            item_content_fingerprint
                        ),
                    )

                    # Historial antiguo: solo agregamos una fila cuando
                    # realmente hubo una llamada nueva a Ollama.
                    self.repository.save_analysis(
                        result.item,
                        profile.name,
                        relevance,
                        None,
                    )

                result.relevance = (
                    relevance
                )

                opportunity_score: (
                    float | None
                ) = None

                if (
                    relevance.is_relevant
                    and relevance.niche_score
                    >= profile.niche_score_min
                ):
                    opportunity_score = (
                        calculate_opportunity_score(
                            result.effective_viral_score,
                            relevance.niche_score,
                        )
                    )

                    result.opportunity_score = (
                        opportunity_score
                    )

                    approved.append(
                        result
                    )

            ranked = approved

            ranked.sort(
                key=lambda x:
                    (
                        x.opportunity_score
                        if (
                            x.opportunity_score
                            is not None
                        )
                        else 0
                    ),
                reverse=True,
            )

        return ranked

    async def update_metrics(
        self,
        profile: SearchProfile,
        *,
        limit: int = 100,
    ) -> list[RankedContent]:
        cached = (
            self.repository.load_cached_candidates(
                profile.name,
                published_within_hours=(
                    profile.published_within_hours
                ),
                limit=limit,
            )
        )

        if not cached:
            return []

        refreshed = (
            await self.platform.refresh_metrics(
                cached
            )
        )

        results: list[
            RankedContent
        ] = []

        for item in refreshed:
            viral = calculate_viral_score(
                item
            )

            self.repository.save_snapshot(
                item,
                viral,
            )

            result = RankedContent(
                item=item,
                viral=viral,
            )

            self._attach_live_metrics(
                result
            )

            results.append(
                result
            )

        results.sort(
            key=lambda x:
                x.effective_viral_score,
            reverse=True,
        )

        return results
