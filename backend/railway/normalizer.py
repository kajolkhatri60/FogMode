from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError

from backend.models.railway import (
    DataProvenance,
    Freshness,
    TrainRunIdentity,
    TrainSnapshot,
    TrainStatus,
)
from backend.railway.client import (
    RailwayErrorCode,
    RailwayProviderError,
)


def parse_timestamp(value: Any) -> datetime | None:
    """Parse an explicitly timezone-aware provider timestamp."""

    if not isinstance(value, str):
        return None

    try:
        timestamp = datetime.fromisoformat(value)

        if timestamp.utcoffset() is None:
            return None

        return timestamp.astimezone(UTC)

    except (ValueError, OverflowError):
        return None


def calculate_freshness(
    source_updated_at: datetime | None,
    fetched_at: datetime,
    max_age_seconds: int = 300,
) -> Freshness:

    if source_updated_at is None:
        return Freshness.UNKNOWN

    age = (fetched_at - source_updated_at).total_seconds()

    if age < 0:
        return Freshness.UNKNOWN

    if age > max_age_seconds:
        return Freshness.STALE

    return Freshness.FRESH


def expected_time(
    stop: dict[str, Any],
    event: str,
    scheduled_time: datetime | None,
    provenance: str,
) -> datetime | None:

    explicit = parse_timestamp(stop.get(f"expected{event}"))

    if explicit is not None:
        return explicit

    if provenance != "predicted":
        return None

    # RailRadar may place predictions in actual timing fields.
    predicted = parse_timestamp(stop.get(f"actual{event}"))

    if predicted is not None:
        return predicted

    delay = stop.get(f"delay{event}")

    if scheduled_time is not None and type(delay) in (int, float):
        try:
            return scheduled_time + timedelta(minutes=delay)
        except (OverflowError, ValueError):
            return None

    return None


def normalize_live_snapshot(
    payload: dict[str, Any],
    requested_run: TrainRunIdentity,
    station_code: str,
    fetched_at: datetime,
    stop_sequence: int | None = None,
    max_age_seconds: int = 300,
) -> TrainSnapshot:

    if fetched_at.utcoffset() is None:
        raise ValueError("Fetch timestamp must be timezone-aware")

    fetched_at = fetched_at.astimezone(UTC)

    if (
        payload.get("trainNumber") != requested_run.train_number
        or payload.get("startDate")
        != requested_run.origin_start_date.isoformat()
    ):
        raise RailwayProviderError(
            RailwayErrorCode.INVALID_RESPONSE,
            "Provider response belongs to a different train run",
        )

    route = payload.get("route")

    if not isinstance(route, list):
        raise RailwayProviderError(
            RailwayErrorCode.INVALID_RESPONSE,
            "Provider response does not contain a valid route",
        )

    matching_stops = [
        stop for stop in route
        if (
            isinstance(stop, dict)
            and stop.get("stationCode") == station_code
            and (
                stop_sequence is None
                or stop.get("sequence") == stop_sequence
            )
        )
    ]

    if not matching_stops:
        raise RailwayProviderError(
            RailwayErrorCode.NOT_FOUND,
            "Station not found in requested train route",
        )

    if len(matching_stops) != 1:
        raise RailwayProviderError(
            RailwayErrorCode.INVALID_RESPONSE,
            "Ambiguous station occurrence; stop sequence is required",
        )

    stop = matching_stops[0]

    if stop.get("isHalt") is False:
        raise RailwayProviderError(
            RailwayErrorCode.NOT_FOUND,
            "Train does not halt at the requested station",
        )

    provenance = stop.get("provenance", "unknown")

    scheduled_arrival = parse_timestamp(
        stop.get("scheduledArrival")
    )
    scheduled_departure = parse_timestamp(
        stop.get("scheduledDeparture")
    )

    actual_arrival = None
    actual_departure = None

    stop_status = stop.get("status")

    if provenance == "observed":
        if stop_status in ("arrived", "at-station", "departed"):
            arrival = parse_timestamp(stop.get("actualArrival"))

            if arrival is not None and arrival <= fetched_at:
                actual_arrival = arrival

        if stop_status == "departed":
            departure = parse_timestamp(stop.get("actualDeparture"))

            if departure is not None and departure <= fetched_at:
                actual_departure = departure

    expected_arrival = expected_time(
        stop, "Arrival", scheduled_arrival, provenance
    )

    expected_departure = expected_time(
        stop, "Departure", scheduled_departure, provenance
    )

    if provenance == "observed" and (
        actual_arrival is not None or actual_departure is not None
    ):
        timing_provenance = DataProvenance.OBSERVED

    elif expected_arrival is not None or expected_departure is not None:
        timing_provenance = DataProvenance.PREDICTED

    elif scheduled_arrival is not None or scheduled_departure is not None:
        timing_provenance = DataProvenance.SCHEDULED

    else:
        timing_provenance = DataProvenance.UNKNOWN

    status = TrainStatus.UNKNOWN

    if payload.get("status") == "cancelled" or stop_status == "cancelled":
        status = TrainStatus.CANCELLED

    elif actual_departure is not None:
        status = TrainStatus.DEPARTED

    elif actual_arrival is not None:
        status = TrainStatus.ARRIVED

    elif stop_status == "upcoming":
        if payload.get("status") == "running":
            status = TrainStatus.RUNNING
        else:
            status = TrainStatus.SCHEDULED

    platform = stop.get("platform")

    if not isinstance(platform, str) or not platform.strip():
        platform = None

    source_updated_at = parse_timestamp(stop.get("lastUpdatedAt"))

    # A live run update can be used as a freshness proxy
    # for predicted timings, but not as an observed stop timestamp.
    if (
        source_updated_at is None
        and provenance == "predicted"
        and payload.get("isLive") is True
    ):
        source_updated_at = parse_timestamp(
            payload.get("lastUpdatedAt")
        )

    try:
        return TrainSnapshot(
            train_number=requested_run.train_number,
            origin_start_date=requested_run.origin_start_date,
            station_code=station_code,
            stop_sequence=stop.get("sequence"),
            scheduled_arrival=scheduled_arrival,
            scheduled_departure=scheduled_departure,
            expected_arrival=expected_arrival,
            expected_departure=expected_departure,
            actual_arrival=actual_arrival,
            actual_departure=actual_departure,
            platform=platform,
            status=status,
            timing_provenance=timing_provenance,
            platform_provenance=DataProvenance.UNKNOWN,
            source="RAILRADAR",
            source_updated_at=source_updated_at,
            fetched_at=fetched_at,
            freshness=calculate_freshness(
                source_updated_at,
                fetched_at,
                max_age_seconds,
            ),
        )

    except ValidationError:
        raise RailwayProviderError(
            RailwayErrorCode.INVALID_RESPONSE,
            "Provider snapshot failed schema validation",
        ) from None
