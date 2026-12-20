"""Resolve passenger-selected booked trains from the railway timetable."""

import re
from datetime import date, datetime
from sys import maxsize

from backend.models.decision import TimeRange
from backend.models.passenger import PassengerProfile
from backend.models.planning import JourneySearchCandidate
from backend.railway.timetable_index import IST, TimetableIndex
from backend.services.decision_bridge import _profile_transfer_bounds
from backend.services.planner import _api_legs, _assess_path


def search_booked_timetable(
    query: dict,
    index: TimetableIndex,
    profile: PassengerProfile,
) -> dict:
    origin = query.get("from", "")
    interchange = query.get("connection_station", "")
    destination = query.get("to", "")

    first_number = query.get("inbound_train", "")
    second_number = query.get("outbound_train", "")

    for station in (origin, interchange, destination):
        if not re.fullmatch(r"[A-Z0-9]{1,10}", station):
            raise ValueError("Invalid journey station.")

    if origin == interchange or interchange == destination:
        raise ValueError("Invalid interchange station.")

    for number in (first_number, second_number):
        if not re.fullmatch(r"[0-9]{1,10}", number):
            raise ValueError("Invalid train number.")

    first_date = date.fromisoformat(query.get("date", ""))
    second_date = date.fromisoformat(query.get("outbound_date", ""))

    if not 0 <= (second_date - first_date).days <= 7:
        raise ValueError("Invalid boarding dates.")

    now = datetime.now(IST)

    inbound = [
        leg
        for leg in index.search(
            origin,
            interchange,
            first_date,
            limit=maxsize,
        )
        if leg.train_number == first_number
    ]

    outbound = [
        leg
        for leg in index.search(
            interchange,
            destination,
            second_date,
            limit=maxsize,
        )
        if leg.train_number == second_number
    ]

    minimum, _, maximum, _ = _profile_transfer_bounds(profile)

    transfer = (
        None
        if profile.stairs_excluded
        else TimeRange(
            low_minutes=minimum / 60,
            high_minutes=maximum / 60,
        )
    )

    candidates = []

    for first in inbound:
        for second in outbound:
            if first.run_key == second.run_key:
                continue

            if second.scheduled_departure <= first.scheduled_arrival:
                continue

            if second.scheduled_departure <= now:
                continue

            # Booked journeys must be assessed even when
            # their estimated transfer time is insufficient.
            path = [first, second]

            candidate = JourneySearchCandidate(
                legs=_api_legs(path, interchange),
                connection_station=interchange,
                assessment=_assess_path(
                    path,
                    interchange,
                    transfer,
                    now,
                ),
                destination_arrival=second.scheduled_arrival,
            )

            candidates.append(candidate.model_dump(mode="json"))

    candidates.sort(
        key=lambda item: (
            item["destination_arrival"],
            item["legs"][0]["from_stop_sequence"],
        )
    )

    return {
        "items": candidates[:20],
        "search_type": "BOOKED",
        "data_mode": "CACHED",
        "source": "OFFLINE_TIMETABLE",
        "operating_days_verified": False,
        "ticket_availability_verified": False,
        "next_cursor": None,
        "disclaimer": (
            "Matched timetable records only. "
            "Confirm train operation and boarding details "
            "against your booked tickets."
        ),
    }
