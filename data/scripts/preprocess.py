from __future__ import annotations

import csv
import gzip
import json
import hashlib
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.railway.preprocessing import audit_schedule_rows, load_schedule
from backend.navigation.station_graph import convert_geojson_file
from backend.railway.timetable_index import TimetableIndex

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
    schedule_input_audit = audit_schedule_rows(schedule_path)
    train_ids = {r["Train No"] for r in rows}
    station_ids = {r["Station Code"] for r in rows if r["Station Code"]}
    pairs = Counter((r["Train No"], r["SEQ"]) for r in rows)
    # Preserve strings and source sequence; reject duplicate train/sequence rows from index.
    duplicates = {k for k, n in pairs.items() if n > 1}
    unique = [r for r in rows if (r["Train No"], r["SEQ"]) not in duplicates]
    with gzip.open(OUT / "schedule_stops.jsonl.gz", "wt", encoding="utf-8") as f:
        for row in unique:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    graph = convert_geojson_file(RAW / "export.geojson", OUT / "station_KYN_graph.json", "KYN")
    generated_index = TimetableIndex.from_jsonl(OUT / "schedule_stops.jsonl.gz")

    hist_path = RAW / "12919.csv"
    hist_count = 0
    reported = 0
    delay_values: list[float] = []
    dates: list[str] = []
    stations: set[str] = set()
    unique_history_rows: list[dict[str, str]] = []
    history_keys: Counter = Counter()
    exact_rows: set[tuple[str, ...]] = set()
    exact_duplicates = 0
    missing_arrival_delay = missing_departure_delay = unreported_rows = 0
    with hist_path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            hist_count += 1
            dates.append(row.get("date", ""))
            stations.add(row.get("station_code", ""))
            missing_arrival_delay += not bool(row.get("delay_arrival_min"))
            missing_departure_delay += not bool(row.get("delay_departure_min"))
            unreported_rows += row.get("reported") != "1"
            reported += row.get("reported") == "1"
            history_keys[(row.get("date", ""), row.get("train_no", ""), row.get("station_code", ""), row.get("seq", ""))] += 1
            packed = tuple(row.values())
            if packed in exact_rows:
                exact_duplicates += 1
                continue
            exact_rows.add(packed)
            unique_history_rows.append(row)
    history_key_counts = Counter((r.get("date", ""), r.get("train_no", ""), r.get("station_code", ""), r.get("seq", "")) for r in unique_history_rows)
    conflicting_history_keys = {key for key, count in history_key_counts.items() if count > 1}
    run_stops: dict[tuple[str, str], list[tuple[int, str, float]]] = {}
    excluded_conflict_rows = 0
    for row in unique_history_rows:
        key = (row.get("date", ""), row.get("train_no", ""), row.get("station_code", ""), row.get("seq", ""))
        if key in conflicting_history_keys:
            excluded_conflict_rows += 1
            continue
        if row.get("reported") != "1":
            continue
        try:
            delay = float(row.get("delay_arrival_min"))
        except (ValueError, TypeError):
            continue
        delay_values.append(delay)
        if row.get("seq", "").isdigit():
            run_stops.setdefault((row.get("date", ""), row.get("train_no", "")), []).append(
                (int(row["seq"]), row.get("station_code", ""), delay))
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
        "schedule": {"source": "train_schedule_india.csv", "sha256": digest(schedule_path), **schedule_input_audit,
                     "validated_rows": len(rows),
                     "unique_train_numbers": len(train_ids), "unique_station_codes": len(station_ids),
                     "duplicate_train_sequence_keys": len(duplicates), "indexed_rows": len(unique),
                     "coverage": "undated timetable snapshot; not live or operating-day verified",
                     "runtime_index": "schedule_stops.jsonl.gz", "index_trains": len(generated_index._trains),
                     "zero_placeholder_departures": sum(r.get("Departure Time") == "00:00:00" for r in rows)},
        "history_12919": {"source": "12919.csv", "sha256": digest(hist_path), "rows": hist_count,
                          "reported_rows": reported, "distinct_station_codes": len(stations),
                          "exact_duplicate_rows": exact_duplicates,
                          "rows_after_exact_deduplication": len(unique_history_rows),
                          "duplicate_date_train_station_sequence_keys": sum(n > 1 for n in history_keys.values()),
                          "duplicate_date_train_station_sequence_rows": sum(n - 1 for n in history_keys.values() if n > 1),
                          "conflicting_keys_after_exact_deduplication": len(conflicting_history_keys),
                          "conflicting_rows_excluded_from_statistics": excluded_conflict_rows,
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
        "timetable_patterns": _audit_csv(RAW / "timetable_patterns_combined.csv", "days_of_week"),
        "station_validation": _audit_station_validation(RAW / "station_validation.csv"),
        "station_graph": {"asset": "station_KYN_graph.json", "status": graph["verification_status"],
                          "pedestrian_features": graph["pedestrian_feature_count"], "nodes": len(graph["nodes"]),
                          "directed_candidate_edges": len(graph["edges"]), "candidate_components": graph["candidate_component_count"],
                          "platforms": len(graph["platforms"]), "usable_verified_edges": sum(e["verified"] for e in graph["edges"]),
                          "limitations": graph["limitations"]},
        "other_inputs": {p.name: {"bytes": p.stat().st_size, "sha256": digest(p)} for p in sorted(RAW.iterdir()) if p.is_file() and p not in (schedule_path, hist_path, RAW / "timetable_patterns_combined.csv", RAW / "station_validation.csv", RAW / "export.geojson")},
        "limitations": ["No labeled passenger connection outcomes", "No matched two-train joint disruption samples", "No validated transfer-time observations", "No complete dated nationwide service calendar", "KYN GeoJSON requires verified graph connectivity"]
    }
    (OUT / "data_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps({"audit": str(OUT / 'data_audit.json'), "schedule_rows_indexed": len(unique),
                      "trains": len(train_ids), "stations": len(station_ids), "history_rows": hist_count,
                      "history_delay_samples": len(delay_values), "station_graph_status": graph["verification_status"],
                      "station_graph_edges": len(graph["edges"]), "station_verified_edges": sum(e["verified"] for e in graph["edges"])}, indent=2))


def _audit_csv(path: Path, key_column: str | None = None) -> dict:
    count = 0
    unique = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = reader.fieldnames or []
        for row in reader:
            count += 1
            if key_column and row.get(key_column) is not None:
                unique.add(row[key_column])
    return {"source": path.name, "sha256": digest(path), "rows": count,
            "columns": headers, f"distinct_{key_column}": sorted(unique) if key_column else None}


def _audit_station_validation(path: Path) -> dict:
    rows = 0
    blank_codes = disconnected = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            rows += 1
            blank_codes += not bool(row.get("station_code", "").strip())
            disconnected += row.get("connected_to_physical_railway", "").lower() == "false"
    return {"source": path.name, "sha256": digest(path), "rows": rows,
            "blank_station_codes": blank_codes, "not_connected_to_physical_railway": disconnected,
            "use": "candidate QA reference only; not nationwide authoritative station identity"}


if __name__ == "__main__":
    main()
