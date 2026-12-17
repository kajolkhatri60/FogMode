"""Small, dependency-free preprocessing helpers for supplied CSV snapshots."""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path


def load_schedule(path: str | Path) -> list[dict[str, str]]:
    """Load ordered stop rows preserving train identifiers and source values as strings."""
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"Train No", "SEQ", "Station Code", "Arrival time", "Departure Time"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"schedule is missing required columns: {sorted(required - set(reader.fieldnames or []))}")
        return sorted((dict(row) for row in reader), key=lambda r: (r["Train No"], _number(r["SEQ"])))


def departures_by_station(rows: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    index: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if row.get("Departure Time") and row["Departure Time"] != "00:00:00":
            index[row["Station Code"]].append(row)
    return dict(index)


def _number(value: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 2**31

