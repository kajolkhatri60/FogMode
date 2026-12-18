"""Normalize railway timetable search results into dated journey legs."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from backend.models.dashboard import ResolvedJourneyLeg

IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class ScheduleSearchResult:
    """Validated timetable results and data-quality information."""

    items: tuple[ResolvedJourneyLeg, ...]
    rejected_count: int

    @property
    def partial(self) -> bool:
        return self.rejected_count > 0


def _require_object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TypeError("Expected an object.")
    return value


def _parse_day(value: Any) -> int:
    if type(value) is not int or value < 1:
        raise ValueError("Invalid railway journey day.")
    return value


def _parse_sequence(value: Any) -> int | None:
    if value is None:
        return None

    if type(value) is not int or value < 0:
        raise ValueError("Invalid station sequence.")

    return value


def _parse_clock(value: Any) -> time:
    if not isinstance(value, str):
        raise TypeError("Missing timetable clock.")

    if not re.fullmatch(r"\d{2}:\d{2}", value):
        raise ValueError("Invalid timetable clock format.")

    return time.fromisoformat(value)


def _normalize_leg(
    row: Any,
    from_station: str,
    to_station: str,
    travel_date: date,
) -> ResolvedJourneyLeg:
    row = _require_object(row)

    train = _require_object(row["train"])
    departure = _require_object(row["from"])
    arrival = _require_object(row["to"])

    if departure["code"] != from_station:
        raise ValueError("Unexpected departure station.")

    if arrival["code"] != to_station:
        raise ValueError("Unexpected arrival station.")

    departure_day = _parse_day(departure["day"])
    arrival_day = _parse_day(arrival["day"])

    if arrival_day < departure_day:
        raise ValueError("Invalid arrival day.")

    origin_start_date = travel_date - timedelta(
        days=departure_day - 1
    )

    arrival_date = travel_date + timedelta(
        days=arrival_day - departure_day
    )

    scheduled_departure = datetime.combine(
        travel_date,
        _parse_clock(departure["departure"]),
        tzinfo=IST,
    ).astimezone(UTC)

    scheduled_arrival = datetime.combine(
        arrival_date,
        _parse_clock(arrival["arrival"]),
        tzinfo=IST,
    ).astimezone(UTC)

    if scheduled_arrival <= scheduled_departure:
        raise ValueError("Arrival must follow departure.")

    return ResolvedJourneyLeg(
        train_number=train["number"],
        origin_start_date=origin_start_date,
        from_station=from_station,
        to_station=to_station,
        from_stop_sequence=_parse_sequence(
            departure.get("sequence")
        ),
        to_stop_sequence=_parse_sequence(
            arrival.get("sequence")
        ),
        scheduled_departure=scheduled_departure,
        scheduled_arrival=scheduled_arrival,
        coach=None,
        interchange_snapshot=None,
    )


def normalize_schedule_search(
    payload: dict[str, Any],
    from_station: str,
    to_station: str,
    travel_date: date,
) -> ScheduleSearchResult:
    """Normalize schedule-only results without inventing live data."""

    for station in (from_station, to_station):
        if not isinstance(station, str) or not re.fullmatch(
            r"[A-Z0-9]{1,10}", station
        ):
            raise ValueError("Invalid station code.")

    if from_station == to_station:
        raise ValueError("Stations must be different.")

    if type(travel_date) is not date:
        raise ValueError("Travel date must be a date.")

    if not isinstance(payload, dict):
        raise TypeError("Invalid schedule search response.")

    rows = payload.get("trains")

    if not isinstance(rows, list):
        raise TypeError("Missing or invalid trains collection.")

    items: list[ResolvedJourneyLeg] = []
    rejected_count = 0

    for row in rows:
        try:
            items.append(
                _normalize_leg(
                    row,
                    from_station,
                    to_station,
                    travel_date,
                )
            )
        except (KeyError, TypeError, ValueError, OverflowError):
            rejected_count += 1

    items.sort(
        key=lambda item: (
            item.scheduled_departure,
            item.scheduled_arrival,
            item.train_number,
        )
    )

    return ScheduleSearchResult(
        items=tuple(items),
        rejected_count=rejected_count,
    )
