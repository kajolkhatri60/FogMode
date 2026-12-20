"""Dated lookup over an undated timetable snapshot, retaining its unverified status."""

from __future__ import annotations

import gzip
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.railway.preprocessing import _number, load_schedule

IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class ScheduleLeg:
    train_number: str
    origin_start_date: date
    from_station: str
    to_station: str
    from_stop_sequence: int
    to_stop_sequence: int
    scheduled_departure: datetime
    scheduled_arrival: datetime
    from_snapshot: dict
    to_snapshot: dict
    source: str = "TIMETABLE"
    operating_days_verified: bool = False

    @property
    def run_key(self) -> str:
        return f"{self.train_number}#{self.origin_start_date.isoformat()}"


def _clock(value: str | None) -> time | None:
    if not value or value.strip() in ("", "00:00", "00:00:00"):
        return None
    try:
        return time.fromisoformat(value.strip())
    except ValueError:
        return None


class TimetableIndex:
    """Indexed by train and ordered stops. Source operating days remain explicitly unknown."""

    def __init__(self, rows: list[dict[str, str]]):
        trains: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in rows:
            trains[row["Train No"]].append(row)
        self._trains = {}
        self._station_names: dict[str, str] = {}
        self._by_station: dict[str, list[tuple[str, int]]] = defaultdict(list)
        self.duplicate_run_keys = 0
        for train_no, stops in trains.items():
            stops.sort(key=lambda row: _number(row.get("SEQ", "")))
            seqs = [_number(row.get("SEQ", "")) for row in stops]
            if len(seqs) != len(set(seqs)):
                self.duplicate_run_keys += 1
                continue
            offsets = self._day_offsets(stops)
            self._trains[train_no] = (stops, offsets)
            for stop in stops:
                code = stop.get("Station Code", "")
                if code:
                    self._station_names.setdefault(code, stop.get("Station Name", ""))
            for index, stop in enumerate(stops):
                if stop.get("Station Code"):
                    self._by_station[stop["Station Code"]].append((train_no, index))

    @property
    def station_codes(self) -> set[str]:
        return set(self._by_station)

    @classmethod
    def from_csv(cls, path: str | Path) -> TimetableIndex:
        return cls(load_schedule(path))

    @classmethod
    def from_jsonl(cls, path: str | Path) -> TimetableIndex:
        path = Path(path)
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as stream:
            rows = [json.loads(line) for line in stream if line.strip()]
        return cls(rows)

    @staticmethod
    def _day_offsets(stops: list[dict[str, str]]) -> dict[tuple[int, str], int]:
        day = 0
        previous: time | None = None
        offsets: dict[tuple[int, str], int] = {}
        for row in stops:
            seq = _number(row.get("SEQ", ""))
            for field, key in (
                ("Arrival time", "arrival"),
                ("Departure Time", "departure"),
            ):
                current = _clock(row.get(field))
                if current is None:
                    continue
                if previous is not None:
                    prior_seconds = (
                        previous.hour * 3600 + previous.minute * 60 + previous.second
                    )
                    current_seconds = (
                        current.hour * 3600 + current.minute * 60 + current.second
                    )
                    if prior_seconds - current_seconds >= 12 * 3600:
                        day += 1
                offsets[(seq, key)] = day
                previous = current
        return offsets

    def resolve_run_leg(
        self,
        *,
        train_number: str,
        origin_start_date: date,
        from_station: str,
        to_station: str,
        from_stop_sequence: int,
        to_stop_sequence: int,
    ) -> ScheduleLeg | None:
        """Resolve an exact dated leg from indexed timetable evidence."""

        train = self._trains.get(train_number)

        if train is None:
            return None

        stops, offsets = train

        positions = {
            _number(stop.get("SEQ", "")): index for index, stop in enumerate(stops)
        }

        start = positions.get(from_stop_sequence)
        end = positions.get(to_stop_sequence)

        if start is None or end is None or start >= end:
            return None

        if (
            stops[start].get("Station Code") != from_station
            or stops[end].get("Station Code") != to_station
        ):
            return None

        departure_offset = offsets.get((from_stop_sequence, "departure"))

        if departure_offset is None:
            return None

        boarding_date = origin_start_date + timedelta(days=departure_offset)

        leg = self._make_leg(
            train_number,
            stops,
            offsets,
            start,
            end,
            boarding_date,
        )

        if leg is None or leg.origin_start_date != origin_start_date:
            return None

        return leg

    def search(
        self,
        from_station: str,
        to_station: str,
        boarding_date: date,
        *,
        limit: int = 50,
        earliest_departure: datetime | None = None,
    ) -> list[ScheduleLeg]:
        """Return schedule candidates for the boarding date; never asserts day-of-week operation."""
        if earliest_departure is not None and earliest_departure.utcoffset() is None:
            raise ValueError("earliest_departure must be timezone-aware")

        if from_station == to_station or limit < 1:
            return []
        candidates: list[ScheduleLeg] = []
        for train_no, i in self._by_station.get(from_station, []):
            stops, offsets = self._trains[train_no]
            for j in range(i + 1, len(stops)):
                target = stops[j]
                if target.get("Station Code") == to_station:
                    leg = self._make_leg(train_no, stops, offsets, i, j, boarding_date)
                    if leg and (
                        earliest_departure is None
                        or leg.scheduled_departure >= earliest_departure
                    ):
                        candidates.append(leg)
                    break
        return sorted(
            candidates,
            key=lambda leg: (
                leg.scheduled_departure,
                leg.scheduled_arrival,
                leg.train_number,
            ),
        )[:limit]

    def search_from(
        self, from_station: str, boarding_date: date, *, limit: int = 10000
    ) -> list[ScheduleLeg]:
        """Return downstream timetable legs from a station to discover possible interchange hubs."""
        candidates: list[ScheduleLeg] = []
        for train_no, i in self._by_station.get(from_station, []):
            stops, offsets = self._trains[train_no]
            for j in range(i + 1, len(stops)):
                leg = self._make_leg(train_no, stops, offsets, i, j, boarding_date)
                if leg:
                    candidates.append(leg)
                    if len(candidates) >= limit:
                        return sorted(
                            candidates,
                            key=lambda x: (
                                x.scheduled_arrival,
                                x.train_number,
                                x.to_station,
                            ),
                        )
        return sorted(
            candidates,
            key=lambda x: (x.scheduled_arrival, x.train_number, x.to_station),
        )

    def _make_leg(
        self,
        train_no: str,
        stops: list[dict[str, str]],
        offsets: dict[tuple[int, str], int],
        source_index: int,
        target_index: int,
        boarding_date: date,
    ) -> ScheduleLeg | None:
        source, target = stops[source_index], stops[target_index]
        from_seq, to_seq = (
            _number(source.get("SEQ", "")),
            _number(target.get("SEQ", "")),
        )
        dep_time, arr_time = (
            _clock(source.get("Departure Time")),
            _clock(target.get("Arrival time")),
        )
        dep_offset, arr_offset = (
            offsets.get((from_seq, "departure")),
            offsets.get((to_seq, "arrival")),
        )
        if (
            dep_time is None
            or arr_time is None
            or dep_offset is None
            or arr_offset is None
        ):
            return None
        origin_date = boarding_date - timedelta(days=dep_offset)
        departure = datetime.combine(boarding_date, dep_time, IST).astimezone(UTC)
        arrival = datetime.combine(
            origin_date + timedelta(days=arr_offset), arr_time, IST
        ).astimezone(UTC)
        if arrival <= departure:
            return None
        return ScheduleLeg(
            train_no,
            origin_date,
            source.get("Station Code", ""),
            target.get("Station Code", ""),
            from_seq,
            to_seq,
            departure,
            arrival,
            self._snapshot(train_no, origin_date, source, from_seq, offsets),
            self._snapshot(train_no, origin_date, target, to_seq, offsets),
        )

    @staticmethod
    def _snapshot(
        train_no: str,
        origin_date: date,
        row: dict[str, str],
        seq: int,
        offsets: dict[tuple[int, str], int],
    ) -> dict:
        arr_time, dep_time = (
            _clock(row.get("Arrival time")),
            _clock(row.get("Departure Time")),
        )
        arr_offset, dep_offset = (
            offsets.get((seq, "arrival")),
            offsets.get((seq, "departure")),
        )
        scheduled_arrival = (
            datetime.combine(
                origin_date + timedelta(days=arr_offset), arr_time, IST
            ).astimezone(UTC)
            if arr_time and arr_offset is not None
            else None
        )
        scheduled_departure = (
            datetime.combine(
                origin_date + timedelta(days=dep_offset), dep_time, IST
            ).astimezone(UTC)
            if dep_time and dep_offset is not None
            else None
        )
        return {
            "train_number": train_no,
            "origin_start_date": origin_date.isoformat(),
            "station_code": row.get("Station Code"),
            "stop_sequence": seq,
            "scheduled_arrival": scheduled_arrival,
            "scheduled_departure": scheduled_departure,
            "status": "SCHEDULED",
            "timing_provenance": "SCHEDULED",
            "platform_provenance": "UNKNOWN",
            "source": "TIMETABLE",
            "source_updated_at": None,
            "fetched_at": None,
            "freshness": "UNKNOWN",
        }
