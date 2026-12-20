"""Persistent, explicitly simulated station assistance."""

import hmac
import secrets
from hashlib import sha256
from typing import Any
from uuid import uuid4

from botocore.exceptions import ClientError

from backend.models.dashboard import JourneyResponse
from backend.models.journey import DataMode, JourneyStatus
from backend.services.rescue_service import build_rescue_plan


class PorterError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class PorterService:
    """Demo bookings stored separately from the monitored journey."""

    def __init__(self, table: Any) -> None:
        self.table = table

    @staticmethod
    def _key(journey_id: str) -> dict[str, str]:
        return {
            "PK": f"PORTER#{journey_id}",
            "SK": "BOOKING",
        }

    @staticmethod
    def _digest(salt: str, otp: str) -> str:
        return sha256(f"{salt}:{otp}".encode()).hexdigest()

    @staticmethod
    def _public(item: dict, now_epoch: int) -> dict:
        status = item["status"]

        if (
            status in {"CONFIRMED", "IN_PROGRESS"}
            and int(item["expires_at"]) <= now_epoch
        ):
            status = "EXPIRED"

        return {
            "booking_id": item["booking_id"],
            "journey_id": item["journey_id"],
            "status": status,
            "mode": "REPLAY",
            "station": item["station"],
            "pickup_landmark": item["pickup_landmark"],
            "expires_at": int(item["expires_at"]),
            "simulation": True,
            "updated_at": int(item.get("updated_at", 0)),
            "tracking_stage": (
                "AT_PICKUP"
                if status == "CONFIRMED" and item.get("arrived_at")
                else "APPROACHING"
                if status == "CONFIRMED"
                else status
            ),
            "pickup_platform": item.get("pickup_platform"),
            "destination_platform": item.get("destination_platform"),
            "pickup_coach": item.get("pickup_coach"),
            "destination_coach": item.get("destination_coach"),
            "luggage": item.get("luggage"),
            "party_size": int(item.get("party_size", 1)),
            "demo_charge_paise": (
                int(item["demo_charge_paise"]) if "demo_charge_paise" in item else None
            ),
            "payment_collected": False,
            "completed_at": (
                int(item["completed_at"]) if "completed_at" in item else None
            ),
            "disclaimer": (
                "Simulated assistance only. No real porter has been assigned."
            ),
        }

    def _read(
        self,
        journey_id: str,
        booking_id: str,
    ) -> dict:
        response = self.table.get_item(
            Key=self._key(journey_id),
            ConsistentRead=True,
        )

        item = response.get("Item")

        if item is None or item["booking_id"] != booking_id:
            raise PorterError(404, "Assistance booking not found.")

        return item

    def _save(self, item: dict) -> None:
        previous = int(item["revision"])
        item["revision"] = previous + 1

        try:
            self.table.put_item(
                Item=item,
                ConditionExpression="#revision = :previous",
                ExpressionAttributeNames={
                    "#revision": "revision",
                },
                ExpressionAttributeValues={
                    ":previous": previous,
                },
            )
        except ClientError as error:
            if error.response["Error"]["Code"] == ("ConditionalCheckFailedException"):
                raise PorterError(409, "Booking changed. Refresh and retry.") from error
            raise

    def request(
        self,
        journey: JourneyResponse,
        option_id: str,
        expected_version: int,
        now,
    ) -> dict:
        if (
            journey.data_mode != DataMode.REPLAY
            or journey.status != JourneyStatus.ACTIVE
            or journey.version != expected_version
        ):
            raise PorterError(
                409, "Assistance requires a current active replay journey."
            )

        plan = build_rescue_plan(journey, now=now)

        if not any(
            option.option_id == option_id and option.kind == "ASSISTANCE"
            for option in plan.options
        ):
            raise PorterError(409, "Assistance option is unavailable.")

        epoch = int(now.timestamp())
        otp = f"{secrets.randbelow(1000000):06d}"
        salt = secrets.token_hex(16)
        operator_token = "porter_" + secrets.token_urlsafe(32)

        item = {
            **self._key(journey.journey_id),
            "booking_id": uuid4().hex,
            "journey_id": journey.journey_id,
            "status": "CONFIRMED",
            "station": journey.connection_station,
            "pickup_landmark": "Simulated assistance meeting point",
            "otp_salt": salt,
            "otp_hash": self._digest(salt, otp),
            "attempts": 0,
            "operator_hash": sha256(operator_token.encode()).hexdigest(),
            "updated_at": epoch,
            "pickup_platform": journey.legs[0].interchange_snapshot.platform
            if journey.legs[0].interchange_snapshot
            else None,
            "destination_platform": journey.legs[1].interchange_snapshot.platform
            if journey.legs[1].interchange_snapshot
            else None,
            "pickup_coach": journey.legs[0].coach,
            "destination_coach": journey.legs[1].coach,
            "luggage": journey.passenger_profile.luggage.value,
            "party_size": journey.passenger_profile.party_size,
            "demo_charge_paise": 15000,
            "revision": 1,
            "expires_at": epoch + 600,
            "ttl_epoch": epoch + 86400,
        }

        try:
            self.table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(PK)",
            )
        except ClientError as error:
            if error.response["Error"]["Code"] == ("ConditionalCheckFailedException"):
                raise PorterError(
                    409, "A demo assistance booking already exists."
                ) from error
            raise

        # The pickup code is intentionally shown once for the demo.
        # It is never stored in plaintext or returned by GET.
        return {
            **self._public(item, epoch),
            "demo_otp": otp,
            "operator_token": operator_token,
        }

    def get(
        self,
        journey_id: str,
        booking_id: str,
        now_epoch: int,
    ) -> dict:
        return self._public(
            self._read(journey_id, booking_id),
            now_epoch,
        )

    def authorize_operator(
        self,
        journey_id: str,
        booking_id: str,
        token: str,
        now_epoch: int,
    ) -> dict:
        item = self._read(journey_id, booking_id)
        supplied_hash = sha256(token.encode()).hexdigest()

        if not hmac.compare_digest(
            item.get("operator_hash", ""),
            supplied_hash,
        ):
            raise PorterError(404, "Assistance booking not found.")

        if int(item["ttl_epoch"]) <= now_epoch:
            raise PorterError(404, "Assistance booking expired.")

        return self._public(item, now_epoch)

    def mark_arrived(
        self,
        journey_id: str,
        booking_id: str,
        now_epoch: int,
    ) -> dict:
        item = self._read(journey_id, booking_id)

        if self._public(item, now_epoch)["status"] != "CONFIRMED":
            raise PorterError(409, "Pickup arrival is unavailable.")

        if not item.get("arrived_at"):
            item["arrived_at"] = now_epoch
            item["updated_at"] = now_epoch
            self._save(item)

        return self._public(item, now_epoch)

    def verify(
        self,
        journey: JourneyResponse,
        booking_id: str,
        otp: str,
        now_epoch: int,
    ) -> dict:
        item = self._read(journey.journey_id, booking_id)

        if (
            journey.status != JourneyStatus.ACTIVE
            or journey.data_mode != DataMode.REPLAY
            or self._public(item, now_epoch)["status"] != "CONFIRMED"
            or int(item["attempts"]) >= 5
        ):
            raise PorterError(409, "Pickup verification unavailable.")

        item["attempts"] = int(item["attempts"]) + 1
        item["updated_at"] = now_epoch

        valid = hmac.compare_digest(
            item["otp_hash"],
            self._digest(item["otp_salt"], otp),
        )

        if valid:
            item["status"] = "IN_PROGRESS"
            item.pop("otp_hash", None)
            item.pop("otp_salt", None)
        elif item["attempts"] >= 5:
            item["status"] = "UNAVAILABLE"
            item.pop("otp_hash", None)
            item.pop("otp_salt", None)

        self._save(item)

        if not valid:
            raise PorterError(400, "Invalid pickup code.")

        return self._public(item, now_epoch)

    def update_status(
        self,
        journey_id: str,
        booking_id: str,
        status: str,
        now_epoch: int,
    ) -> dict:
        item = self._read(journey_id, booking_id)
        current = self._public(item, now_epoch)["status"]

        allowed = (
            status == "CANCELLED" and current in {"CONFIRMED", "IN_PROGRESS"}
        ) or (status == "COMPLETED" and current == "IN_PROGRESS")

        if not allowed:
            raise PorterError(409, "Invalid assistance status transition.")

        item["status"] = status
        item["updated_at"] = now_epoch
        if status == "COMPLETED":
            item["completed_at"] = now_epoch
        item.pop("otp_hash", None)
        item.pop("otp_salt", None)

        self._save(item)

        return self._public(item, now_epoch)
