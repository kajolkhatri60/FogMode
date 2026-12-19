"""Consent-based, expiring, read-only family journey sharing."""

import hmac
import secrets
from hashlib import sha256
from typing import Any

from botocore.exceptions import ClientError

from backend.models.dashboard import JourneyResponse
from backend.models.journey import JourneyStatus
from backend.repositories.journey import (
    _decode_journey,
    hash_owner_token,
)


class ShareError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class FamilySharingService:
    def __init__(self, activity_table: Any, journey_table: Any) -> None:
        self.activity_table = activity_table
        self.journey_table = journey_table

    @staticmethod
    def _key(share_id: str) -> dict[str, str]:
        return {
            "PK": f"SHARE#{share_id}",
            "SK": "ACCESS",
        }

    def create(
        self,
        journey: JourneyResponse,
        owner_token: str,
        expires_in_seconds: int,
        now_epoch: int,
    ) -> dict:
        if journey.status != JourneyStatus.ACTIVE:
            raise ShareError(409, "Only active journeys can be shared.")

        if not 60 <= expires_in_seconds <= 86400:
            raise ShareError(400, "Invalid sharing duration.")

        token = secrets.token_urlsafe(32)
        share_id = sha256(token.encode()).hexdigest()
        expires = now_epoch + expires_in_seconds

        self.activity_table.put_item(
            Item={
                **self._key(share_id),
                "journey_id": journey.journey_id,
                "owner_hash": hash_owner_token(owner_token),
                "revoked": False,
                "expires_at": expires,
                "ttl_epoch": expires,
            },
            ConditionExpression="attribute_not_exists(PK)",
        )

        return {
            "share_id": share_id,
            "share_token": token,
            "expires_at": expires,
            "read_only": True,
        }

    def read(
        self,
        share_token: str,
        now_epoch: int,
    ) -> dict:
        share_id = sha256(share_token.encode()).hexdigest()

        record = self.activity_table.get_item(
            Key=self._key(share_id),
            ConsistentRead=True,
        ).get("Item")

        if (
            record is None
            or record["revoked"]
            or int(record["expires_at"]) <= now_epoch
        ):
            raise ShareError(404, "Shared journey unavailable.")

        item = self.journey_table.get_item(
            Key={"journey_id": record["journey_id"]},
            ConsistentRead=True,
        ).get("Item")

        if (
            item is None
            or not hmac.compare_digest(
                item.get("owner_hash", ""),
                record["owner_hash"],
            )
            or (
                item.get("ttl_epoch") is not None
                and int(item["ttl_epoch"]) <= now_epoch
            )
        ):
            raise ShareError(404, "Shared journey unavailable.")

        journey = _decode_journey(item)
        legs = []

        for leg in journey.legs:
            snapshot = leg.interchange_snapshot

            legs.append(
                {
                    "train_number": leg.train_number,
                    "origin_start_date": leg.origin_start_date.isoformat(),
                    "from_station": leg.from_station,
                    "to_station": leg.to_station,
                    "scheduled_departure": leg.scheduled_departure.isoformat(),
                    "scheduled_arrival": leg.scheduled_arrival.isoformat(),
                    "train_status": snapshot.status.value if snapshot else None,
                    "freshness": snapshot.freshness.value if snapshot else None,
                    "platform": snapshot.platform if snapshot else None,
                    "expected_arrival": (
                        snapshot.expected_arrival.isoformat()
                        if snapshot and snapshot.expected_arrival
                        else None
                    ),
                    "expected_departure": (
                        snapshot.expected_departure.isoformat()
                        if snapshot and snapshot.expected_departure
                        else None
                    ),
                }
            )

        assessment = journey.assessment
        alert = journey.latest_alert

        return {
            "journey_id": journey.journey_id,
            "version": journey.version,
            "status": journey.status.value,
            "data_mode": journey.data_mode.value,
            "connection_station": journey.connection_station,
            "legs": legs,
            "assessment": {
                "risk_level": assessment.risk_level.value,
                "buffer_seconds": assessment.buffer_seconds,
                "evaluated_at": assessment.evaluated_at.isoformat(),
                "recommended_action": assessment.recommended_action.value,
            },
            "latest_alert": (
                {
                    "risk_level": alert.risk_level.value,
                    "type": alert.type,
                    "created_at": alert.created_at.isoformat(),
                }
                if alert
                else None
            ),
            "updated_at": journey.updated_at.isoformat(),
            "read_only": True,
            "expires_at": int(record["expires_at"]),
        }

    def revoke(
        self,
        journey_id: str,
        owner_token: str,
        share_id: str,
    ) -> None:
        try:
            self.activity_table.update_item(
                Key=self._key(share_id),
                UpdateExpression="SET revoked = :true",
                ConditionExpression=(
                    "attribute_exists(PK) "
                    "AND journey_id = :journey "
                    "AND owner_hash = :owner"
                ),
                ExpressionAttributeValues={
                    ":true": True,
                    ":journey": journey_id,
                    ":owner": hash_owner_token(owner_token),
                },
            )
        except ClientError as error:
            if error.response["Error"]["Code"] == ("ConditionalCheckFailedException"):
                raise ShareError(404, "Share link not found.") from error
            raise
