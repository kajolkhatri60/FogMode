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

    runtime_data = (
        Path("data/scenarios/journey_normal.json"),
        Path("data/processed/schedule_stops.jsonl.gz"),
    )

    for relative in runtime_data:
        source = ROOT / relative

        if not source.is_file():
            raise FileNotFoundError(
                f"Required runtime data missing: {relative}"
            )

        destination = artifact / relative
        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        shutil.copy2(source, destination)

        print(f"Packaged runtime data: {relative}")

    print(f"FogMode source packaged into {artifact}")


if __name__ == "__main__":
    main()
