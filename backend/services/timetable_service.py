"""Shared timetable access for journey search and alternative services."""

import os
import re
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

from backend.models.decision import TimeRange
from backend.models.passenger import PassengerProfile
from backend.railway.timetable_index import IST, TimetableIndex
from backend.services.booked_timetable import search_booked_timetable
from backend.services.decision_bridge import _profile_transfer_bounds
from backend.services.planner import plan_from_timetable
from backend.services.replay_resolver import JourneyDataUnavailableError


@lru_cache(maxsize=1)
def replay_timetable() -> TimetableIndex:
    """Explicitly synthetic timetable for reproducible demonstrations."""

    services = [
        ("12919", "AAA", "22:00", "KYN", "10:00", 0, 8),
        ("12101", "KYN", "10:45", "BBB", "13:30", 2, 10),
        ("90001", "KYN", "11:45", "BBB", "14:30", 0, 1),
        ("90002", "KYN", "12:30", "BBB", "15:30", 0, 1),
        ("90003", "KYN", "14:00", "BBB", "17:00", 0, 1),
    ]

    rows = []

    for number, origin, departure, destination, arrival, seq1, seq2 in services:
        rows.extend(
            [
                {
                    "Train No": number,
                    "Station Code": origin,
                    "Station Name": origin,
                    "SEQ": str(seq1),
                    "Arrival time": "",
                    "Departure Time": departure,
                },
                {
                    "Train No": number,
                    "Station Code": destination,
                    "Station Name": destination,
                    "SEQ": str(seq2),
                    "Arrival time": arrival,
                    "Departure Time": "",
                },
            ]
        )

    return TimetableIndex(rows)


@lru_cache(maxsize=2)
def _load_timetable(filename: str) -> TimetableIndex:
    return TimetableIndex.from_jsonl(Path(filename))


def get_timetable(mode: str) -> TimetableIndex:
    if mode == "REPLAY":
        return replay_timetable()

    if mode != "CACHED":
        raise ValueError("Unsupported timetable data mode.")

    filename = os.environ.get("FOGMODE_TIMETABLE_PATH", "")

    if not filename or not Path(filename).is_file():
        raise JourneyDataUnavailableError(
            "No configured offline timetable is available."
        )

    return _load_timetable(filename)


def _profile(query: dict) -> PassengerProfile:
    avoid_stairs = query.get("avoid_stairs", "false")

    if avoid_stairs not in ("true", "false"):
        raise ValueError("Invalid avoid_stairs preference.")

    party_size = int(query.get("party_size", "1"))

    if not 1 <= party_size <= 20:
        raise ValueError("Invalid party size.")

    return PassengerProfile(
        mobility=query.get("mobility", "STANDARD"),
        luggage=query.get("luggage", "NONE"),
        station_familiarity=query.get(
            "station_familiarity",
            "UNKNOWN",
        ),
        party_size=party_size,
        avoid_stairs=avoid_stairs == "true",
    )


def search_timetable(
    query: dict,
    *,
    connections: bool,
) -> dict:
    if connections and query.get("search_type") == "BOOKED":
        if query.get("data_mode", "CACHED") != "CACHED":
            raise ValueError("Booked lookup requires timetable data.")

        return search_booked_timetable(
            query,
            get_timetable("CACHED"),
            _profile(query),
        )

    origin = query.get("from", "")
    destination = query.get("to", "")

    if (
        not re.fullmatch(r"[A-Z0-9]{1,10}", origin)
        or not re.fullmatch(r"[A-Z0-9]{1,10}", destination)
        or origin == destination
    ):
        raise ValueError("Invalid origin or destination.")

    boarding_date = date.fromisoformat(query.get("date", ""))
    mode = query.get("data_mode", "CACHED")
    limit = int(query.get("limit", "10"))

    if not 1 <= limit <= 20:
        raise ValueError("Search limit must be between 1 and 20.")

    index = get_timetable(mode)

    departure_after = query.get("departure_after", "")

    if departure_after:
        if not re.fullmatch(r"[0-9]{2}:[0-9]{2}", departure_after):
            raise ValueError("Invalid departure time.")

        preferred_time = time.fromisoformat(departure_after)
    else:
        preferred_time = time.min

    start = datetime.combine(boarding_date, preferred_time, IST)

    now = start if mode == "REPLAY" else datetime.now(IST)

    earliest = max(start, now)

    if connections:
        profile = _profile(query)

        minimum, _, maximum, _ = _profile_transfer_bounds(profile)

        transfer = (
            None
            if profile.stairs_excluded
            else TimeRange(
                low_minutes=minimum / 60,
                high_minutes=maximum / 60,
            )
        )

        result = plan_from_timetable(
            index,
            origin=origin,
            destination=destination,
            boarding_date=boarding_date,
            earliest_departure=earliest,
            transfer_for_station={station: transfer for station in index.station_codes},
            now=now,
            limit=limit,
        )

        response = result.model_dump(mode="json")

    else:
        legs = index.search(
            origin,
            destination,
            boarding_date,
            earliest_departure=earliest,
            limit=limit,
        )

        response = {
            "items": [
                {
                    "train_number": leg.train_number,
                    "origin_start_date": leg.origin_start_date.isoformat(),
                    "from_station": leg.from_station,
                    "to_station": leg.to_station,
                    "from_stop_sequence": leg.from_stop_sequence,
                    "to_stop_sequence": leg.to_stop_sequence,
                    "scheduled_departure": leg.scheduled_departure.isoformat(),
                    "scheduled_arrival": leg.scheduled_arrival.isoformat(),
                    "coach": None,
                }
                for leg in legs
            ],
            "next_cursor": None,
        }

    response.update(
        {
            "data_mode": mode,
            "source": (
                "SYNTHETIC_TIMETABLE" if mode == "REPLAY" else "OFFLINE_TIMETABLE"
            ),
            "operating_days_verified": False,
            "ticket_availability_verified": False,
            "disclaimer": (
                "Demonstration services only; not real railway departures."
                if mode == "REPLAY"
                else "Scheduled candidates only. Verify service operation and tickets."
            ),
        }
    )

    return response


def alternative_services(journey, ready: datetime):
    """Search the next 48 boarding hours using existing timetable data."""

    mode = "REPLAY" if journey.data_mode.value == "REPLAY" else "CACHED"

    try:
        index = get_timetable(mode)
    except JourneyDataUnavailableError:
        return []

    inbound, outbound = journey.legs
    boarding_date = ready.astimezone(IST).date()

    candidates = []

    for offset in range(3):
        for leg in index.search(
            journey.connection_station,
            outbound.to_station,
            boarding_date + timedelta(days=offset),
            earliest_departure=ready,
            limit=20,
        ):
            identity = (
                leg.train_number,
                leg.origin_start_date,
            )

            if identity in {
                (inbound.train_number, inbound.origin_start_date),
                (outbound.train_number, outbound.origin_start_date),
            }:
                continue

            if leg.scheduled_departure > ready + timedelta(hours=48):
                continue

            candidates.append(leg)

    candidates.sort(
        key=lambda leg: (
            leg.scheduled_departure,
            leg.scheduled_arrival,
            leg.train_number,
        )
    )

    return candidates[:5]
