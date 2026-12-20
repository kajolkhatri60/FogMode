"""Dated, risk-aware timetable joins returning the shared API response model."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import lru_cache
from sys import maxsize

from backend.models.assessment import TransferBasis
from backend.models.dashboard import ResolvedJourneyLeg
from backend.models.decision import TimeRange
from backend.models.journey import DataMode
from backend.models.planning import JourneySearchCandidate, JourneySearchResponse
from backend.models.railway import TrainSnapshot
from backend.railway.timetable_index import IST, ScheduleLeg, TimetableIndex
from backend.risk_engine.assessment import assess_snapshots


def plan_connections(
    legs: list[ScheduleLeg],
    *,
    origin: str,
    destination: str,
    earliest_departure: datetime,
    transfer_for_station: dict[str, TimeRange | None],
    now: datetime | None = None,
    maximum_legs: int = 2,
    limit: int = 10,
) -> list[JourneySearchCandidate]:
    """Join dated services; unknown transfer duration remains UNKNOWN, never zero minutes."""
    if earliest_departure.tzinfo is None or earliest_departure.utcoffset() is None:
        raise ValueError("earliest_departure must be timezone-aware")
    if maximum_legs < 2 or limit < 1:
        return []
    maximum_legs = min(maximum_legs, 2)  # API v1 models exactly two legs.
    now = now or datetime.now(earliest_departure.tzinfo)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    outgoing: dict[str, list[ScheduleLeg]] = {}
    for leg in legs:
        dep, arr = leg.scheduled_departure, leg.scheduled_arrival
        if dep is None or arr is None or arr <= dep:
            continue
        outgoing.setdefault(leg.from_station, []).append(leg)
    for rows in outgoing.values():
        rows.sort(key=lambda row: row.scheduled_departure)

    results: list[JourneySearchCandidate] = []

    def visit(
        station: str,
        ready: datetime,
        path: list[ScheduleLeg],
        run_keys: set[str],
        visited: set[str],
    ) -> None:
        if station == destination and path:
            if len(path) != 2:
                return
            connection_station = path[-2].to_station if len(path) > 1 else None
            transfer = (
                transfer_for_station.get(connection_station)
                if connection_station
                else None
            )
            assessment = _assess_path(path, connection_station, transfer, now)
            api_legs = _api_legs(path, connection_station)
            results.append(
                JourneySearchCandidate(
                    legs=api_legs,
                    connection_station=connection_station,
                    assessment=assessment,
                    destination_arrival=path[-1].scheduled_arrival,
                    ticket_availability="UNKNOWN",
                )
            )
            return
        if len(path) >= maximum_legs:
            return
        for leg in outgoing.get(station, []):
            run_key = f"{leg.train_number}#{leg.origin_start_date.isoformat()}"
            if run_key in run_keys or leg.to_station in visited:
                continue
            if leg.scheduled_departure < ready:
                continue
            if path:
                if leg.scheduled_departure <= path[-1].scheduled_arrival:
                    continue
                interchange = path[-1].to_station
                transfer = transfer_for_station.get(interchange)
                if transfer is None:
                    # Keep a possible itinerary visible, but its API assessment is UNKNOWN.
                    if leg.scheduled_departure <= path[-1].scheduled_arrival:
                        continue
                elif leg.scheduled_departure < path[-1].scheduled_arrival + timedelta(
                    minutes=transfer.high_minutes
                ):
                    continue
            visit(
                leg.to_station,
                leg.scheduled_arrival,
                path + [leg],
                run_keys | {run_key},
                visited | {leg.to_station},
            )

    visit(origin, max(earliest_departure, now), [], set(), {origin})
    rank = {
        "NORMAL": 0,
        "CAUTION": 1,
        "HIGH_RISK": 2,
        "UNKNOWN": 3,
        "LIKELY_INFEASIBLE": 4,
    }
    results.sort(
        key=lambda candidate: (
            rank[candidate.assessment.risk_level],
            candidate.destination_arrival,
            len(candidate.legs),
        )
    )
    return results[:limit]


def diverse_recommendations(
    candidates: list[JourneySearchCandidate],
    limit: int,
) -> list[JourneySearchCandidate]:
    """Diversify ranked journeys without deleting timetable records."""
    groups = {}

    for candidate in candidates:
        groups.setdefault(candidate.assessment.risk_level, []).append(candidate)

    selected = []

    for group in groups.values():
        departures = set()
        patterns = set()
        first_pass = []
        second_pass = []
        repeated = []

        for candidate in group:
            first, last = candidate.legs
            departure = first.scheduled_departure.astimezone(IST)

            window = (
                departure.date(),
                departure.hour // 2,
            )

            pattern = (
                candidate.connection_station,
                first.scheduled_departure,
                first.scheduled_arrival,
                last.scheduled_departure,
                last.scheduled_arrival,
            )

            if pattern in patterns:
                repeated.append(candidate)
                continue

            patterns.add(pattern)

            if window not in departures:
                departures.add(window)
                first_pass.append(candidate)
            else:
                second_pass.append(candidate)

        selected.extend(first_pass)
        selected.extend(second_pass)
        selected.extend(repeated)

        if len(selected) >= limit:
            break

    return selected[:limit]


def scheduled_margin_rank(assessment) -> int:
    """Rank scheduled suitability without changing live risk."""
    available = assessment.available_seconds
    minimum = assessment.transfer.min_seconds
    maximum = assessment.transfer.max_seconds

    if available is None or minimum is None or maximum is None:
        return 2

    if available < minimum:
        return 3

    if assessment.risk_level == "UNKNOWN":
        return 2

    if assessment.risk_level in ("HIGH_RISK", "LIKELY_INFEASIBLE"):
        return 1

    if available - maximum >= 600:
        return 0

    return 1


def plan_from_timetable(
    index: TimetableIndex,
    *,
    origin: str,
    destination: str,
    boarding_date: date,
    earliest_departure: datetime,
    transfer_for_station: dict[str, TimeRange | None],
    now: datetime | None = None,
    limit: int = 10,
    onward_services_per_hub: int = 20,
) -> JourneySearchResponse:
    """Run India timetable index through the two-leg planner and return API response envelope.

    Every result is a schedule candidate: operating days, live running and ticket availability remain
    unverified. Unknown interchange duration yields an UNKNOWN assessment rather than zero transfer.
    """
    candidates: list[JourneySearchCandidate] = []
    seen: set[tuple[str, str, str, str, str]] = set()
    if origin == destination or limit < 1 or onward_services_per_hub < 1:
        return JourneySearchResponse(items=[])

    if earliest_departure.utcoffset() is None:
        raise ValueError("earliest_departure must be timezone-aware")

    now = now or datetime.now(IST)

    if now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    ready = max(earliest_departure, now)

    @lru_cache(maxsize=512)
    def onward_services(hub, day):
        return index.search(
            hub,
            destination,
            day,
            limit=maxsize,
        )

    for inbound in index.search_from(origin, boarding_date):
        hub = inbound.to_station

        if hub == destination or hub == origin or inbound.scheduled_departure < ready:
            continue

        connection_date = inbound.scheduled_arrival.astimezone(IST).date()

        # Bound the search to avoid arbitrary day-long layovers.
        latest = inbound.scheduled_arrival + timedelta(hours=6)

        transfer = transfer_for_station.get(hub)

        onward_ready = inbound.scheduled_arrival + timedelta(
            minutes=transfer.high_minutes if transfer else 0
        )

        for day in (
            connection_date,
            connection_date + timedelta(days=1),
        ):
            eligible = [
                leg
                for leg in onward_services(hub, day)
                if onward_ready <= leg.scheduled_departure <= latest
            ][:onward_services_per_hub]

            for outbound in eligible:
                key = (
                    inbound.train_number,
                    inbound.origin_start_date.isoformat(),
                    hub,
                    outbound.train_number,
                    outbound.origin_start_date.isoformat(),
                )

                if key in seen:
                    continue

                seen.add(key)

                candidates.extend(
                    plan_connections(
                        [inbound, outbound],
                        origin=origin,
                        destination=destination,
                        earliest_departure=ready,
                        transfer_for_station=transfer_for_station,
                        now=now,
                        maximum_legs=2,
                        limit=1,
                    )
                )

    rank = {
        "NORMAL": 0,
        "CAUTION": 1,
        "HIGH_RISK": 2,
        "UNKNOWN": 3,
        "LIKELY_INFEASIBLE": 4,
    }
    candidates.sort(
        key=lambda c: (
            rank[c.assessment.risk_level],
            scheduled_margin_rank(c.assessment),
            c.destination_arrival,
            c.legs[0].train_number,
            c.legs[1].train_number,
        )
    )
    return JourneySearchResponse(
        items=diverse_recommendations(candidates, limit),
        data_mode=DataMode.CACHED,
        next_cursor=None,
    )


def _snapshot_from_dict(raw: dict) -> TrainSnapshot:
    return TrainSnapshot.model_validate(raw)


def _api_legs(
    path: list[ScheduleLeg], connection_station: str | None
) -> list[ResolvedJourneyLeg]:
    output = []
    for index, leg in enumerate(path):
        if connection_station and len(path) == 2:
            snapshot = leg.to_snapshot if index == 0 else leg.from_snapshot
            interchange = _snapshot_from_dict(snapshot)
        else:
            interchange = None
        output.append(
            ResolvedJourneyLeg(
                train_number=leg.train_number,
                origin_start_date=leg.origin_start_date,
                from_station=leg.from_station,
                to_station=leg.to_station,
                from_stop_sequence=leg.from_stop_sequence,
                to_stop_sequence=leg.to_stop_sequence,
                scheduled_departure=leg.scheduled_departure,
                scheduled_arrival=leg.scheduled_arrival,
                interchange_snapshot=interchange,
            )
        )
    return output


def _assess_path(
    path: list[ScheduleLeg],
    connection_station: str | None,
    transfer: TimeRange | None,
    now: datetime,
):
    inbound = _snapshot_from_dict(path[-2].to_snapshot)
    outbound = _snapshot_from_dict(path[-1].from_snapshot)
    return assess_snapshots(
        inbound,
        outbound,
        transfer=transfer,
        now=now,
        data_mode=DataMode.CACHED,
        transfer_basis=TransferBasis.FALLBACK if transfer else TransferBasis.UNKNOWN,
    )
