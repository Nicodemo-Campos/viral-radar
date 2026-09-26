from __future__ import annotations

import os
import sys
from pathlib import Path


FORBIDDEN_NAMES = {
    ".env",
    "settings.json",
    "viral.db",
}

FORBIDDEN_SUFFIXES = {
    ".gguf",
}


def load_local_api_key(
    project_root: Path,
) -> str:
    env_file = (
        project_root
        / ".env"
    )

    if not env_file.exists():
        return ""

    try:
        text = env_file.read_text(
            encoding="utf-8",
            errors="ignore",
        )
    except OSError:
        return ""

    for line in text.splitlines():
        if (
            line.strip()
            .startswith(
                "YOUTUBE_API_KEY="
            )
        ):
            return (
                line.split(
                    "=",
                    1,
                )[1]
                .strip()
                .strip(
                    "\"'"
                )
            )

    return ""


def main() -> int:
    if len(sys.argv) != 2:
        print(
            "Uso: python build/audit_build.py dist/ViralRadar"
        )
        return 2

    dist = Path(
        sys.argv[1]
    ).resolve()

    if not dist.exists():
        print(
            f"No existe: {dist}"
        )
        return 2

    problems: list[
        str
    ] = []

    for path in dist.rglob(
        "*"
    ):
        if not path.is_file():
            continue

        if (
            path.name.lower()
            in FORBIDDEN_NAMES
        ):
            problems.append(
                f"Archivo sensible incluido: {path}"
            )

        if (
            path.suffix.lower()
            in FORBIDDEN_SUFFIXES
        ):
            problems.append(
                f"Modelo GGUF incluido: {path}"
            )

    project_root = (
        Path(__file__)
        .resolve()
        .parent
        .parent
    )

    api_key = (
        load_local_api_key(
            project_root
        )
    )

    # El valor de .env no debería aparecer en ningún artefacto.
    if len(api_key) >= 12:
        needle = api_key.encode(
            "utf-8"
        )

        for path in dist.rglob(
            "*"
        ):
            if not path.is_file():
                continue

            try:
                with path.open(
                    "rb"
                ) as handle:
                    while True:
                        chunk = handle.read(
                            4 * 1024 * 1024
                        )

                        if not chunk:
                            break

                        if needle in chunk:
                            problems.append(
                                "API key local encontrada dentro de "
                                f"{path}"
                            )
                            break
            except OSError:
                pass

    if problems:
        print(
            "BUILD RECHAZADO"
        )

        for problem in problems:
            print(
                " - "
                + problem
            )

        return 1

    print(
        "✓ Auditoría OK"
    )
    print(
        "✓ Sin .env"
    )
    print(
        "✓ Sin settings.json"
    )
    print(
        "✓ Sin viral.db"
    )
    print(
        "✓ Sin modelos .gguf"
    )

    if api_key:
        print(
            "✓ La API key local no aparece en el build"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(
        main()
    )
