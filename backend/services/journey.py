"""Passenger journey lifecycle and idempotent creation."""

import hashlib
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime

from backend.models.dashboard import JourneyResponse
from backend.models.journey import (
    CreateJourneyRequest,
    JourneyStatus,
)
from backend.repositories.journey import (
    DynamoJourneyRepository,
    hash_owner_token,
)
from backend.services.journey_switch import (
    InvalidSwitchError,
    prepare_switch,
)


class JourneyNotFoundError(Exception):
    """Journey does not exist or is not owned by the caller."""


class JourneyConflictError(Exception):
    """Journey version or lifecycle conflicts with the request."""


class IdempotencyConflictError(Exception):
    """An existing creation key was reused with different input."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


def creation_identity(
    owner_token: str,
    idempotency_key: str,
) -> str:
    """Derive an opaque journey identifier for an owner and request key."""

    if not isinstance(idempotency_key, str) or not re.fullmatch(
        r"[A-Za-z0-9._:-]{1,128}", idempotency_key
    ):
        raise ValueError("Invalid idempotency key.")

    material = json.dumps(
        [
            hash_owner_token(owner_token),
            "POST /v1/journeys",
            idempotency_key,
        ]
    )

    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()

    return f"j_{digest}"


def creation_request_hash(request: CreateJourneyRequest) -> str:
    """Calculate a stable digest of the validated creation request."""

    canonical = json.dumps(
        request.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class JourneyService:
    """Coordinate repository operations and initial journey resolution."""

    def __init__(
        self,
        repository: DynamoJourneyRepository,
        resolver: Callable[
            [CreateJourneyRequest, str, datetime],
            JourneyResponse,
        ],
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.repository = repository
        self.resolver = resolver
        self.clock = clock
        self.activity_table = None

    def create(
        self,
        request: CreateJourneyRequest,
        owner_token: str,
        idempotency_key: str,
    ) -> JourneyResponse:
        now = self.clock()
        now_epoch = int(now.timestamp())

        journey_id = creation_identity(
            owner_token,
            idempotency_key,
        )

        request_hash = creation_request_hash(request)

        try:
            existing = self.repository.get_creation_replay(
                journey_id,
                owner_token,
                request_hash,
                now_epoch,
            )
        except ValueError as error:
            raise IdempotencyConflictError(
                "Creation key conflicts with an existing journey."
            ) from error

        if existing is not None:
            return existing

        journey = self.resolver(
            request,
            journey_id,
            now,
        )

        if journey.journey_id != journey_id:
            raise ValueError("Resolver returned an invalid journey ID.")

        monitor_due = now_epoch + 60
        monitor_until = now_epoch + 7200

        if request.data_mode == "REPLAY":
            monitor_due = now_epoch + 5
            journey = journey.model_copy(
                update={
                    "next_evaluation_at": datetime.fromtimestamp(monitor_due, tz=UTC)
                }
            )

        if request.data_mode == "TIMETABLE":
            if journey.next_evaluation_at is None:
                raise ValueError("Timetable journey requires evaluation time.")

            monitor_due = int(journey.next_evaluation_at.timestamp())

            monitor_until = int(journey.legs[1].scheduled_departure.timestamp()) + 1800

        created = self.repository.create(
            journey,
            owner_token,
            monitor_due_at=monitor_due,
            monitor_until_epoch=monitor_until,
            now_epoch=now_epoch,
            request_hash=request_hash,
        )

        if created:
            return journey

        try:
            original = self.repository.get_creation_replay(
                journey_id,
                owner_token,
                request_hash,
                now_epoch,
            )
        except ValueError as error:
            raise IdempotencyConflictError(
                "Concurrent creation request conflicts."
            ) from error

        if original is None:
            raise JourneyConflictError("Journey creation could not be confirmed.")

        return original

    def get(
        self,
        journey_id: str,
        owner_token: str,
        *,
        advance_replay: bool = False,
    ) -> JourneyResponse:
        journey = self.repository.get_owned(
            journey_id,
            owner_token,
            int(self.clock().timestamp()),
        )

        if journey is None:
            raise JourneyNotFoundError("Journey not found.")

        if (
            advance_replay
            and journey.data_mode == "REPLAY"
            and journey.status == JourneyStatus.ACTIVE
            and journey.version == 1
            and (self.clock() - journey.created_at).total_seconds() >= 5
        ):
            from backend.services.monitor_worker import JourneyMonitorWorker

            lease = self.repository.claim_due(
                journey_id,
                int(self.clock().timestamp()),
                lease_seconds=30,
            )

            if lease is not None:
                worker = JourneyMonitorWorker(
                    journey_repo=self.repository,
                    resolver=self.resolver,
                    clock=self.clock,
                )
                worker._process_lease(lease)

                updated = self.repository.get_owned(
                    journey_id,
                    owner_token,
                    int(self.clock().timestamp()),
                )

                if updated is not None:
                    return updated

        return journey

    def switch(
        self,
        journey_id: str,
        owner_token: str,
        option_id: str,
        expected_version: int,
    ) -> JourneyResponse:
        """Switch an active journey to a validated replay alternative."""

        current = self.get(journey_id, owner_token)

        if (
            current.version != expected_version
            or current.status != JourneyStatus.ACTIVE
        ):
            raise JourneyConflictError("Journey changed before switching.")

        now = self.clock()

        try:
            updated = prepare_switch(current, option_id, now)
        except InvalidSwitchError as error:
            raise JourneyConflictError(
                "Alternative is no longer selectable."
            ) from error

        committed = self.repository.replace_connection(
            current,
            updated,
            owner_token,
            int(now.timestamp()),
        )

        if not committed:
            raise JourneyConflictError("Journey changed during switching.")

        return updated

    def end(
        self,
        journey_id: str,
        owner_token: str,
        expected_version: int,
        terminal_status: JourneyStatus,
    ) -> JourneyResponse:
        current = self.get(
            journey_id,
            owner_token,
        )

        if (
            current.version != expected_version
            or current.status != JourneyStatus.ACTIVE
        ):
            raise JourneyConflictError("Journey has changed or is no longer active.")

        updated = self.repository.cancel(
            journey_id,
            owner_token,
            expected_version,
            int(self.clock().timestamp()),
            terminal_status=terminal_status,
        )

        if updated is None:
            raise JourneyConflictError("Journey changed during the update.")

        return updated
