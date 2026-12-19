"""Collect structured, unverified passenger observations."""

import json
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any, Literal, Self

from botocore.exceptions import ClientError
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from backend.models.dashboard import JourneyResponse
from backend.repositories.journey import hash_owner_token


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["TRANSFER_TIME", "STATION_CONDITION"]
    station_code: str = Field(pattern=r"^[A-Z0-9]{1,10}$")
    observed_at: AwareDatetime

    duration_seconds: int | None = Field(
        default=None,
        strict=True,
        ge=1,
        le=7200,
    )

    condition: (
        Literal[
            "CROWDED",
            "CLOSED",
            "LIFT_UNAVAILABLE",
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def validate_observation(self) -> Self:
        if self.type == "TRANSFER_TIME":
            if self.duration_seconds is None or self.condition is not None:
                raise ValueError("Invalid transfer-time feedback.")
        elif self.condition is None or self.duration_seconds is not None:
            raise ValueError("Invalid station-condition feedback.")

        return self


class FeedbackError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class PassengerFeedbackService:
    def __init__(self, table: Any) -> None:
        self.table = table

    def submit(
        self,
        journey: JourneyResponse,
        request: FeedbackRequest,
        owner_token: str,
        idempotency_key: str,
        now: datetime,
    ) -> dict:
        if request.station_code != journey.connection_station:
            raise FeedbackError(400, "Feedback station does not match journey.")

        if request.observed_at > now + timedelta(seconds=60):
            raise FeedbackError(400, "Observation timestamp is in the future.")

        if request.observed_at < now - timedelta(days=7):
            raise FeedbackError(400, "Observation is too old.")

        payload = request.model_dump(mode="json")

        request_hash = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

        owner_hash = hash_owner_token(owner_token)

        report_id = sha256(
            f"{owner_hash}:{journey.journey_id}:{idempotency_key}".encode()
        ).hexdigest()[:32]

        epoch = int(now.timestamp())

        key = {
            "PK": f"FEEDBACK#{journey.journey_id}",
            "SK": report_id,
        }

        item = {
            **key,
            "report_id": report_id,
            "journey_id": journey.journey_id,
            "journey_version": journey.version,
            "data_mode": journey.data_mode.value,
            "owner_hash": owner_hash,
            "request_hash": request_hash,
            "observation": payload,
            "status": "PENDING_REVIEW",
            "created_at": epoch,
            "ttl_epoch": epoch + 30 * 86400,
        }

        try:
            self.table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(PK)",
            )
        except ClientError as error:
            if error.response["Error"]["Code"] != ("ConditionalCheckFailedException"):
                raise

            existing = self.table.get_item(
                Key=key,
                ConsistentRead=True,
            ).get("Item")

            if existing is None or existing["request_hash"] != request_hash:
                raise FeedbackError(409, "Feedback request key conflicts.") from error

        return {
            "report_id": report_id,
            "status": "PENDING_REVIEW",
            "used_for_calibration": False,
            "message": "Observation recorded for validation.",
        }
