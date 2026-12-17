from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from backend.models.decision import TimeRange


@dataclass(frozen=True)
class ScheduledLeg:
    train_number: str
    from_station: str
    to_station: str
    departure: datetime
    arrival: datetime
    source: str = "TIMETABLE"


def plan_connections(legs: list[ScheduledLeg], *, origin: str, destination: str,
                     earliest_departure: datetime, transfer_for_station: dict[str, TimeRange],
                     maximum_legs: int = 2, limit: int = 10) -> list[list[ScheduledLeg]]:
    """Find dated feasible paths from a supplied timetable snapshot; does not claim ticket validity."""
    outgoing: dict[str, list[ScheduledLeg]] = {}
    for leg in legs:
        if leg.arrival < leg.departure:
            continue
        outgoing.setdefault(leg.from_station, []).append(leg)
    for rows in outgoing.values():
        rows.sort(key=lambda x: x.departure)
    found: list[list[ScheduledLeg]] = []
    def search(station: str, ready: datetime, path: list[ScheduledLeg], seen: set[str]) -> None:
        if station == destination and path:
            found.append(path)
            return
        if len(path) >= maximum_legs:
            return
        for leg in outgoing.get(station, []):
            if leg.departure < ready or leg.train_number in seen:
                continue
            search(leg.to_station, leg.arrival + timedelta(minutes=transfer_for_station.get(leg.to_station, TimeRange(0, 0)).high_minutes),
                   path + [leg], seen | {leg.train_number})
    search(origin, earliest_departure, [], set())
    found.sort(key=lambda p: (p[-1].arrival, len(p)))
    return found[:limit]

