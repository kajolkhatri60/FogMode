"""Small, dependency-free preprocessing helpers for supplied CSV snapshots."""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path


def load_schedule(path: str | Path) -> list[dict[str, str]]:
    """Load valid ordered stops, preserving train identifiers and source values as strings.

    Rows with a missing train/station identifier or nonnumeric stop sequence are excluded from the
    runtime index; the audit script reports them as quarantined instead of guessing an order.
    """
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"Train No", "SEQ", "Station Code", "Arrival time", "Departure Time"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(
                f"schedule is missing required columns: {sorted(required - set(reader.fieldnames or []))}"
            )
        valid = []
        for row in reader:
            item = dict(row)
            if (
                not (item.get("Train No") or "").strip()
                or not (item.get("Station Code") or "").strip()
                or _parse_seq(item.get("SEQ")) is None
            ):
                continue
            item["SEQ"] = str(_parse_seq(item["SEQ"]))
            valid.append(item)
        return sorted(valid, key=lambda r: (r["Train No"], _number(r["SEQ"])))


def departures_by_station(
    rows: list[dict[str, str]],
) -> dict[str, list[dict[str, str]]]:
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


def _parse_seq(value: str | None) -> int | None:
    try:
        parsed = int(value) if value is not None else None
        return parsed if parsed is not None and parsed >= 0 else None
    except (TypeError, ValueError):
        return None


def audit_schedule_rows(path: str | Path) -> dict:
    """Count raw/invalid rows and normalized duplicate train-sequence keys."""
    from collections import Counter

    raw_rows = invalid_sequence_rows = invalid_identity_rows = 0
    key_counts: Counter = Counter()
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            raw_rows += 1
            train = (row.get("Train No") or "").strip()
            station = (row.get("Station Code") or "").strip()
            seq = _parse_seq(row.get("SEQ"))
            if seq is None:
                invalid_sequence_rows += 1
            if not train or not station:
                invalid_identity_rows += 1
            if train and seq is not None:
                key_counts[(train, seq)] += 1
    return {
        "raw_rows": raw_rows,
        "invalid_sequence_rows_quarantined": invalid_sequence_rows,
        "invalid_identity_rows_quarantined": invalid_identity_rows,
        "duplicate_train_sequence_keys": sum(
            count > 1 for count in key_counts.values()
        ),
        "duplicate_rows_in_keys": sum(
            count - 1 for count in key_counts.values() if count > 1
        ),
    }
