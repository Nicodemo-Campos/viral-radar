from __future__ import annotations

import re
from pathlib import Path

import yaml

from app.paths import profiles_dir as default_profiles_dir
from app.profiles.models import SearchProfile


_PROFILE_NAME_RE = re.compile(
    r"^[A-Za-z0-9_-]+$"
)


class ProfileStoreError(RuntimeError):
    pass


class InvalidProfileNameError(
    ProfileStoreError
):
    pass


class ProfileAlreadyExistsError(
    ProfileStoreError
):
    pass


class ProfileStore:
    """
    CRUD de profiles/*.yaml con escritura atómica.

    El nombre del perfil también es el nombre del archivo:
        programming -> profiles/programming.yaml
    """

    def __init__(
        self,
        profiles_dir: Path | None = None,
    ):
        self.profiles_dir = (
            profiles_dir
            if profiles_dir is not None
            else default_profiles_dir()
        )
        self.profiles_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

    @staticmethod
    def validate_name(
        name: str,
    ) -> str:
        name = name.strip()

        if not name:
            raise InvalidProfileNameError(
                "El nombre del perfil no puede estar vacío."
            )

        if not _PROFILE_NAME_RE.fullmatch(
            name
        ):
            raise InvalidProfileNameError(
                "Usa solo letras, números, guion (-) "
                "y guion bajo (_)."
            )

        return name

    def path_for(
        self,
        name: str,
    ) -> Path:
        name = self.validate_name(
            name
        )

        return (
            self.profiles_dir
            / f"{name}.yaml"
        )

    def list_names(
        self,
    ) -> list[str]:
        if not self.profiles_dir.exists():
            return []

        return sorted(
            path.stem
            for path
            in self.profiles_dir.glob(
                "*.yaml"
            )
        )

    def load(
        self,
        name: str,
    ) -> SearchProfile:
        path = self.path_for(
            name
        )

        if not path.exists():
            raise ProfileStoreError(
                f"No existe el perfil: {name}"
            )

        try:
            raw = yaml.safe_load(
                path.read_text(
                    encoding="utf-8"
                )
            )
        except Exception as exc:
            raise ProfileStoreError(
                f"No pude leer {path.name}: {exc}"
            ) from exc

        if raw is None:
            raw = {}

        try:
            profile = (
                SearchProfile
                .model_validate(
                    raw
                )
            )
        except Exception as exc:
            raise ProfileStoreError(
                "El YAML existe, pero no cumple "
                f"el esquema del perfil:\n{exc}"
            ) from exc

        return profile

    def _serialize(
        self,
        profile: SearchProfile,
    ) -> str:
        payload = profile.model_dump(
            mode="python"
        )

        return yaml.safe_dump(
            payload,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
            width=1000,
        )

    def save(
        self,
        profile: SearchProfile,
        *,
        original_name: str | None = None,
    ) -> Path:
        new_name = self.validate_name(
            profile.name
        )

        original_name = (
            self.validate_name(
                original_name
            )
            if original_name
            else None
        )

        target = self.path_for(
            new_name
        )

        if (
            target.exists()
            and original_name != new_name
        ):
            raise ProfileAlreadyExistsError(
                f"Ya existe un perfil llamado '{new_name}'."
            )

        text = self._serialize(
            profile
        )

        tmp = target.with_suffix(
            ".yaml.tmp"
        )

        tmp.write_text(
            text,
            encoding="utf-8",
        )

        tmp.replace(
            target
        )

        if (
            original_name
            and original_name != new_name
        ):
            old_path = self.path_for(
                original_name
            )

            if old_path.exists():
                old_path.unlink()

        return target

    def duplicate(
        self,
        source_name: str,
        new_name: str,
    ) -> SearchProfile:
        new_name = self.validate_name(
            new_name
        )

        target = self.path_for(
            new_name
        )

        if target.exists():
            raise ProfileAlreadyExistsError(
                f"Ya existe un perfil llamado '{new_name}'."
            )

        source = self.load(
            source_name
        )

        duplicate = source.model_copy(
            deep=True,
            update={
                "name": new_name,
            },
        )

        self.save(
            duplicate
        )

        return duplicate

    def delete(
        self,
        name: str,
    ) -> None:
        path = self.path_for(
            name
        )

        if not path.exists():
            return

        path.unlink()

    def create_template(
        self,
        name: str,
    ) -> SearchProfile:
        name = self.validate_name(
            name
        )

        return SearchProfile(
            name=name,
            description=(
                "Describe aquí el nicho "
                "y el tipo de contenido buscado."
            ),
            search_queries=[
                "example topic",
            ],
            topic_signals=[
                "example",
            ],
            keywords=[],
            exclude_keywords=[],
            languages=[
                "en",
                "es",
            ],
            regions=[],
            published_within_hours=72,
            max_duration_seconds=180,
            min_views=0,
            viral_score_min=0,
            niche_score_min=65,
            llm_candidate_limit=25,
            max_search_queries_per_run=5,
        )
