"""Copy approved FogMode source files into a Lambda build artifact."""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    artifact = Path(sys.argv[1]).resolve()
    artifact.mkdir(parents=True, exist_ok=True)

    for source in (ROOT / "backend").rglob("*.py"):
        relative = source.relative_to(ROOT)
        destination = artifact / relative

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        shutil.copy2(source, destination)

    fixture = Path(
        "data/scenarios/journey_normal.json"
    )

    destination = artifact / fixture

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    shutil.copy2(ROOT / fixture, destination)

    print(f"FogMode source packaged into {artifact}")


if __name__ == "__main__":
    main()
