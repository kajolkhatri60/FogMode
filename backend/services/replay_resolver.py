"""Resolve explicitly labelled synthetic demonstration journeys."""

from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.models.dashboard import JourneyResponse
from backend.models.journey import (
    CreateJourneyRequest,
    DataMode,
    JourneyStatus,
)


class JourneyDataUnavailableError(Exception):
    """Required journey evidence is unavailable."""

    def __init__(
        self,
        message: str = "Required journey data is unavailable.",
        *,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class InvalidConnectionError(Exception):
    """Requested train legs do not match a supported connection."""




def replay_day_offset(
    reference: datetime,
    now: datetime,
) -> timedelta:
    """Move the simulation to the current Indian calendar date."""
    ist = ZoneInfo("Asia/Kolkata")

    return (
        now.astimezone(ist).date()
        - reference.astimezone(ist).date()
    )


def _shift_replay_dates(value, offset: timedelta):
    """Shift all nested dates and timestamps by one consistent offset."""
    if isinstance(value, (datetime, date)):
        return value + offset

    if isinstance(value, dict):
        return {
            key: _shift_replay_dates(item, offset)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [
            _shift_replay_dates(item, offset)
            for item in value
        ]

    return value


def rebase_replay_journey(
    fixture: JourneyResponse,
    now: datetime,
) -> JourneyResponse:
    """Create a dated simulation without altering relative timings."""
    offset = replay_day_offset(
        fixture.assessment.evaluated_at,
        now,
    )

    shifted = _shift_replay_dates(
        fixture.model_dump(mode="python"),
        offset,
    )

    # Monitoring runs against the real server clock,
    # while the railway events use the simulation clock.
    shifted["next_evaluation_at"] = now + timedelta(seconds=60)

    return JourneyResponse.model_validate(shifted)


class ReplayJourneyResolver:
    """Resolve a validated demonstration fixture without live requests."""

    def __init__(
        self,
        fixture_path: Path,
        enabled: bool = False,
    ) -> None:
        self.fixture_path = fixture_path
        self.enabled = enabled

    def __call__(
        self,
        request: CreateJourneyRequest,
        journey_id: str,
        now: datetime,
    ) -> JourneyResponse:
        if request.data_mode != DataMode.REPLAY:
            raise JourneyDataUnavailableError(
                "Live journey resolution is not available yet."
            )

        if not self.enabled:
            raise JourneyDataUnavailableError(
                "Replay mode is disabled."
            )

        try:
            fixture = JourneyResponse.model_validate_json(
                self.fixture_path.read_text()
            )
        except (OSError, ValueError) as error:
            raise JourneyDataUnavailableError(
                "Demonstration data is unavailable."
            ) from error

        if fixture.data_mode != DataMode.REPLAY:
            raise JourneyDataUnavailableError(
                "Invalid demonstration fixture."
            )

        if request.connection_station != fixture.connection_station:
            raise InvalidConnectionError(
                "Connection does not match the demonstration."
            )

        if request.passenger_profile != fixture.passenger_profile:
            raise InvalidConnectionError(
                "Passenger profile does not match the demonstration."
            )

        for supplied, resolved in zip(
            request.legs,
            fixture.legs,
            strict=True,
        ):
            if (
                supplied.train_number != resolved.train_number
                or supplied.origin_start_date
                != resolved.origin_start_date
                or supplied.from_station != resolved.from_station
                or supplied.to_station != resolved.to_station
                or supplied.coach != resolved.coach
            ):
                raise InvalidConnectionError(
                    "Train leg does not match the demonstration."
                )

            if (
                supplied.from_stop_sequence is not None
                and supplied.from_stop_sequence
                != resolved.from_stop_sequence
            ):
                raise InvalidConnectionError(
                    "Boarding station sequence does not match."
                )

            if (
                supplied.to_stop_sequence is not None
                and supplied.to_stop_sequence
                != resolved.to_stop_sequence
            ):
                raise InvalidConnectionError(
                    "Arrival station sequence does not match."
                )

        fixture = rebase_replay_journey(fixture, now)

        journey = fixture.model_copy(
            update={
                "journey_id": journey_id,
                "version": 1,
                "status": JourneyStatus.ACTIVE,
                "data_mode": DataMode.REPLAY,
                "created_at": now,
                "updated_at": now,
                "latest_alert": None,
                "next_evaluation_at": (
                    fixture.next_evaluation_at
                    or fixture.assessment.evaluated_at
                    + timedelta(seconds=60)
                ),
            }
        )

        return JourneyResponse.model_validate_json(
            journey.model_dump_json()
        )
