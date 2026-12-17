from __future__ import annotations

import csv
import json
import hashlib
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.railway.preprocessing import load_schedule

RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    schedule_path = RAW / "train_schedule_india.csv"
    rows = load_schedule(schedule_path)
    train_ids = {r["Train No"] for r in rows}
    station_ids = {r["Station Code"] for r in rows if r["Station Code"]}
    pairs = Counter((r["Train No"], r["SEQ"]) for r in rows)
    # Preserve strings and source sequence; reject duplicate train/sequence rows from index.
    duplicates = {k for k, n in pairs.items() if n > 1}
    unique = [r for r in rows if (r["Train No"], r["SEQ"]) not in duplicates]
    with (OUT / "schedule_stops.jsonl").open("w", encoding="utf-8") as f:
        for row in unique:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    hist_path = RAW / "12919.csv"
    hist_count = 0
    reported = 0
    delay_values: list[float] = []
    dates: list[str] = []
    stations: set[str] = set()
    run_stops: dict[tuple[str, str], list[tuple[int, str, float]]] = {}
    history_keys: Counter = Counter()
    exact_rows: set[tuple[str, ...]] = set()
    exact_duplicates = 0
    missing_arrival_delay = missing_departure_delay = unreported_rows = 0
    with hist_path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            hist_count += 1
            packed = tuple(row.values())
            if packed in exact_rows:
                exact_duplicates += 1
            else:
                exact_rows.add(packed)
            dates.append(row.get("date", ""))
            stations.add(row.get("station_code", ""))
            missing_arrival_delay += not bool(row.get("delay_arrival_min"))
            missing_departure_delay += not bool(row.get("delay_departure_min"))
            unreported_rows += row.get("reported") != "1"
            history_keys[(row.get("date", ""), row.get("train_no", ""), row.get("station_code", ""), row.get("seq", ""))] += 1
            if row.get("reported") == "1":
                reported += 1
                value = row.get("delay_arrival_min")
                try:
                    delay = float(value)
                    delay_values.append(delay)
                    if row.get("seq", "").isdigit():
                        run_stops.setdefault((row.get("date", ""), row.get("train_no", "")), []).append(
                            (int(row["seq"]), row.get("station_code", ""), delay))
                except (ValueError, TypeError):
                    pass
    delay_values.sort()
    def quantile(q: float):
        if not delay_values:
            return None
        return delay_values[min(len(delay_values) - 1, int(q * (len(delay_values) - 1)))]

    remaining_changes: list[float] = []
    for stops in run_stops.values():
        stops.sort()
        for previous, current in zip(stops, stops[1:]):
            # A stop-to-stop reported-delay change is only a historical proxy, not live ETA error.
            if current[0] > previous[0]:
                remaining_changes.append(current[2] - previous[2])
    remaining_changes.sort()
    def q(values: list[float], fraction: float):
        return values[min(len(values) - 1, int(fraction * (len(values) - 1)))] if values else None

    audit = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "schedule": {"source": "train_schedule_india.csv", "sha256": digest(schedule_path), "rows": len(rows),
                     "unique_train_numbers": len(train_ids), "unique_station_codes": len(station_ids),
                     "duplicate_train_sequence_keys": len(duplicates), "indexed_rows": len(unique),
                     "coverage": "undated timetable snapshot; not live or operating-day verified"},
        "history_12919": {"source": "12919.csv", "sha256": digest(hist_path), "rows": hist_count,
                          "reported_rows": reported, "distinct_station_codes": len(stations),
                          "exact_duplicate_rows": exact_duplicates,
                          "duplicate_date_train_station_sequence_keys": sum(n > 1 for n in history_keys.values()),
                          "unreported_rows": unreported_rows,
                          "missing_arrival_delay_rows": missing_arrival_delay,
                          "missing_departure_delay_rows": missing_departure_delay,
                          "date_min": min(dates) if dates else None, "date_max": max(dates) if dates else None,
                          "arrival_delay_samples": len(delay_values), "arrival_delay_quantiles_minutes":
                          {"p10": quantile(.10), "p50": quantile(.50), "p90": quantile(.90)},
                          "reported_stop_to_stop_delay_change_samples": len(remaining_changes),
                          "reported_stop_to_stop_delay_change_quantiles_minutes":
                          {"p10": q(remaining_changes, .10), "p50": q(remaining_changes, .50), "p90": q(remaining_changes, .90)},
                          "warning": "Historical total delay quantiles are descriptive only; do not add them to live ETA or treat as remaining-delay uncertainty."},
        "other_inputs": {p.name: {"bytes": p.stat().st_size, "sha256": digest(p)} for p in sorted(RAW.iterdir()) if p.is_file() and p not in (schedule_path, hist_path)},
        "limitations": ["No labeled passenger connection outcomes", "No matched two-train joint disruption samples", "No validated transfer-time observations", "No complete dated nationwide service calendar", "KYN GeoJSON requires verified graph connectivity"]
    }
    (OUT / "data_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps({"audit": str(OUT / 'data_audit.json'), "schedule_rows_indexed": len(unique),
                      "trains": len(train_ids), "stations": len(station_ids), "history_rows": hist_count,
                      "history_delay_samples": len(delay_values)}, indent=2))


if __name__ == "__main__":
    main()
