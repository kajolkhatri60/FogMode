"""Build a station autocomplete catalogue from timetable records."""

import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SOURCE = ROOT / "data/processed/schedule_stops.jsonl.gz"

OUTPUT = ROOT / "frontend/public/data/stations.json"

if not SOURCE.is_file():
    raise SystemExit(f"Timetable dataset unavailable: {SOURCE}")

stations = defaultdict(Counter)

with gzip.open(SOURCE, "rt", encoding="utf-8") as stream:
    for line in stream:
        row = json.loads(line)

        code = str(
            row.get("Station Code") or ""
        ).strip().upper()

        name = str(
            row.get("Station Name") or ""
        ).strip()

        if not re.fullmatch(r"[A-Z0-9]{1,10}", code):
            continue

        if not name:
            continue

        stations[code][name] += 1

catalogue = []

for code, names in stations.items():
    name = names.most_common(1)[0][0]

    catalogue.append({
        "code": code,
        "name": name,
        "aliases": sorted(names),
    })

catalogue.sort(
    key=lambda item: (item["name"], item["code"])
)

OUTPUT.parent.mkdir(
    parents=True,
    exist_ok=True,
)

OUTPUT.write_text(
    json.dumps(
        catalogue,
        ensure_ascii=False,
        separators=(",", ":"),
    ),
    encoding="utf-8",
)

print("Station catalogue generated.")
print("Unique stations:", len(catalogue))
print("Size KB:", round(OUTPUT.stat().st_size / 1024, 2))

for item in catalogue:
    if item["code"] in {"KYN", "KJT", "LNL", "PUNE"}:
        print(item)
