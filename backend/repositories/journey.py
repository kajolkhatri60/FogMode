"""DynamoDB persistence and ownership controls for passenger journeys."""

import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from backend.models.dashboard import JourneyResponse, PublishStatus
from backend.models.journey import JourneyStatus
from backend.services.journey_updates import with_update_history

MONITOR_SHARDS = 4
TERMINAL_RETENTION_SECONDS = 7 * 24 * 60 * 60


def hash_owner_token(token: str) -> str:
    """Hash a high-entropy guest token before storing it."""

    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", token):
        raise ValueError("Invalid journey owner token.")

    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()

    return f"sha256:{digest}"


def monitor_shard(journey_id: str) -> str:
    """Deterministically distribute journeys across monitoring shards."""

    digest = hashlib.sha256(journey_id.encode("utf-8")).digest()

    shard = int.from_bytes(digest[:4], byteorder="big") % MONITOR_SHARDS

    return f"ACTIVE#{shard:02d}"


def _decimal_json(value: Any) -> int | float:
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)

        return float(value)

    raise TypeError("Unsupported database value.")


def _encode_journey(journey: JourneyResponse) -> dict[str, Any]:
    """Convert the validated response into DynamoDB-friendly values."""

    return json.loads(
        journey.model_dump_json(),
        parse_float=Decimal,
    )


def _decode_journey(item: dict[str, Any]) -> JourneyResponse:
    """Project public fields without exposing internal metadata."""

    public = {
        field: item[field] for field in JourneyResponse.model_fields if field in item
    }

    return JourneyResponse.model_validate_json(
        json.dumps(
            public,
            default=_decimal_json,
        )
    )


def _conditional_failure(error: ClientError) -> bool:
    return error.response["Error"]["Code"] == "ConditionalCheckFailedException"


@dataclass(frozen=True)
class JourneyLease:
    """Exclusive temporary ownership of one monitoring evaluation."""

    lease_id: str
    journey: JourneyResponse
    expires_at_epoch: int
    monitor_until_epoch: int


@dataclass(frozen=True)
class DueJourneyPage:
    """One bounded page of monitoring candidates."""

    journey_ids: tuple[str, ...]
    next_key: dict[str, Any] | None


class DynamoJourneyRepository:
    """Persist journeys and enforce ownership and concurrency."""

    def __init__(self, table: Any) -> None:
        self.table = table

    def create(
        self,
        journey: JourneyResponse,
        owner_token: str,
        *,
        monitor_due_at: int,
        monitor_until_epoch: int,
        now_epoch: int,
        request_hash: str | None = None,
    ) -> bool:
        """Create an active journey without overwriting an existing ID."""

        if journey.version != 1:
            raise ValueError("New journey version must be one.")

        if journey.status != JourneyStatus.ACTIVE:
            raise ValueError("New journey must be active.")

        if journey.next_evaluation_at is None:
            raise ValueError("Active journey requires an evaluation time.")

        if monitor_until_epoch <= now_epoch or monitor_due_at >= monitor_until_epoch:
            raise ValueError("Invalid journey monitoring window.")

        item = _encode_journey(journey)

        if request_hash is not None:
            original = journey.model_dump_json()

            if len(original.encode("utf-8")) > 100 * 1024:
                raise ValueError("Creation response exceeds storage limit.")

            item["creation_request_hash"] = request_hash
            item["creation_response_json"] = original

        item.update(
            {
                "schema_version": 1,
                "owner_hash": hash_owner_token(owner_token),
                "monitor_pk": monitor_shard(journey.journey_id),
                "monitor_due_at": monitor_due_at,
                "monitor_until_epoch": monitor_until_epoch,
                "assessment_input_refs": {},
                "alert_episode": 0,
                "alert_policy_state": {},
            }
        )

        try:
            self.table.put_item(
                Item=item,
                ConditionExpression=("attribute_not_exists(journey_id)"),
            )
        except ClientError as error:
            if _conditional_failure(error):
                return False

            raise

        return True

    def get_owned(
        self,
        journey_id: str,
        owner_token: str,
        now_epoch: int,
    ) -> JourneyResponse | None:
        """Retrieve a journey only when the owner token matches."""

        owner_hash = hash_owner_token(owner_token)

        response = self.table.get_item(
            Key={"journey_id": journey_id},
            ConsistentRead=True,
        )

        item = response.get("Item")

        if item is None:
            return None

        if not hmac.compare_digest(
            item.get("owner_hash", ""),
            owner_hash,
        ):
            return None

        ttl_epoch = item.get("ttl_epoch")

        if ttl_epoch is not None and int(ttl_epoch) <= now_epoch:
            return None

        return _decode_journey(item)

    def get_for_assistance(
        self,
        journey_id: str,
        now_epoch: int,
    ) -> JourneyResponse | None:
        """Internal lookup after booking-specific authorization."""
        response = self.table.get_item(
            Key={"journey_id": journey_id},
            ConsistentRead=True,
        )
        item = response.get("Item")

        if item is None:
            return None

        ttl = item.get("ttl_epoch")
        if ttl is not None and int(ttl) <= now_epoch:
            return None

        return _decode_journey(item)

    def cancel(
        self,
        journey_id: str,
        owner_token: str,
        expected_version: int,
        now_epoch: int,
        terminal_status: JourneyStatus = JourneyStatus.CANCELLED,
    ) -> JourneyResponse | None:
        """End an owned journey using optimistic concurrency."""

        if terminal_status not in (
            JourneyStatus.CANCELLED,
            JourneyStatus.COMPLETED,
        ):
            raise ValueError("Invalid terminal journey status.")

        current = self.get_owned(
            journey_id,
            owner_token,
            now_epoch,
        )

        if (
            current is None
            or current.status != JourneyStatus.ACTIVE
            or current.version != expected_version
        ):
            return None

        updated_at = max(
            current.updated_at,
            datetime.fromtimestamp(now_epoch, tz=UTC),
        )

        try:
            response = self.table.update_item(
                Key={"journey_id": journey_id},
                UpdateExpression=(
                    "SET #status = :cancelled, "
                    "#version = #version + :one, "
                    "updated_at = :updated, "
                    "next_evaluation_at = :null, "
                    "ttl_epoch = :ttl "
                    "REMOVE monitor_pk, monitor_due_at, "
                    "lease_id, lease_until_epoch"
                ),
                ConditionExpression=(
                    "owner_hash = :owner AND #status = :active AND #version = :expected"
                ),
                ExpressionAttributeNames={
                    "#status": "status",
                    "#version": "version",
                },
                ExpressionAttributeValues={
                    ":cancelled": terminal_status.value,
                    ":active": "ACTIVE",
                    ":one": 1,
                    ":expected": expected_version,
                    ":owner": hash_owner_token(owner_token),
                    ":updated": updated_at.isoformat(),
                    ":null": None,
                    ":ttl": (now_epoch + TERMINAL_RETENTION_SECONDS),
                },
                ReturnValues="ALL_NEW",
            )
        except ClientError as error:
            if _conditional_failure(error):
                return None

            raise

        return _decode_journey(response["Attributes"])

    def replace_connection(
        self,
        previous: JourneyResponse,
        updated: JourneyResponse,
        owner_token: str,
        now_epoch: int,
    ) -> bool:
        """Atomically replace an owned replay connection."""

        updated = JourneyResponse.model_validate_json(updated.model_dump_json())

        timetable = previous.data_mode.value == "CACHED" and all(
            leg.interchange_snapshot is not None
            and leg.interchange_snapshot.source == "TIMETABLE"
            for leg in (*previous.legs, *updated.legs)
        )

        replay = previous.data_mode.value == "REPLAY"

        if (
            updated.journey_id != previous.journey_id
            or updated.version != previous.version + 1
            or updated.created_at != previous.created_at
            or updated.passenger_profile != previous.passenger_profile
            or updated.connection_station != previous.connection_station
            or updated.legs[0] != previous.legs[0]
            or updated.legs[1].to_station != previous.legs[1].to_station
            or updated.status != JourneyStatus.ACTIVE
            or not (replay or timetable)
            or updated.data_mode != previous.data_mode
            or updated.next_evaluation_at is None
        ):
            raise ValueError("Invalid replacement journey.")

        due = int(updated.next_evaluation_at.timestamp())

        if due <= now_epoch:
            raise ValueError("Invalid monitoring deadline.")

        updated = with_update_history(previous, updated)
        monitor_until = int(updated.legs[1].scheduled_departure.timestamp()) + 1800

        if timetable and (
            monitor_until <= due
            or monitor_until - 1800 <= now_epoch
            or monitor_until - 1800 > int(previous.created_at.timestamp()) + 7 * 86400
        ):
            raise ValueError("Invalid replacement monitoring window.")

        window_update = ", monitor_until_epoch = :new_until" if timetable else ""

        window_condition = (
            "AND monitor_until_epoch > :now "
            if timetable
            else "AND monitor_until_epoch >= :due "
        )

        public = _encode_journey(updated)

        try:
            self.table.update_item(
                Key={"journey_id": previous.journey_id},
                UpdateExpression=(
                    "SET #legs = :legs, "
                    "#assessment = :assessment, "
                    "#version = :new_version, "
                    "updated_at = :updated, "
                    "next_evaluation_at = :evaluation, "
                    "monitor_due_at = :due, "
                    "latest_alert = :null, update_history = :history"
                    + window_update
                    + " REMOVE lease_id, lease_until_epoch"
                ),
                ConditionExpression=(
                    "owner_hash = :owner "
                    "AND #version = :expected "
                    "AND #status = :active "
                    "AND data_mode = :mode "
                    + window_condition
                    + "AND attribute_exists(monitor_pk) "
                    "AND (attribute_not_exists(lease_until_epoch) "
                    "OR lease_until_epoch <= :now)"
                ),
                ExpressionAttributeNames={
                    "#legs": "legs",
                    "#assessment": "assessment",
                    "#version": "version",
                    "#status": "status",
                },
                ExpressionAttributeValues={
                    ":legs": public["legs"],
                    ":assessment": public["assessment"],
                    ":history": public["update_history"],
                    ":new_version": updated.version,
                    ":updated": public["updated_at"],
                    ":evaluation": public["next_evaluation_at"],
                    ":due": due,
                    ":null": None,
                    ":owner": hash_owner_token(owner_token),
                    ":expected": previous.version,
                    ":active": "ACTIVE",
                    ":mode": previous.data_mode.value,
                    **({":new_until": monitor_until} if timetable else {}),
                    ":now": now_epoch,
                },
            )
        except ClientError as error:
            if _conditional_failure(error):
                return False
            raise

        return True

    def query_due_page(
        self,
        shard: int,
        now_epoch: int,
        *,
        limit: int = 25,
        cursor: dict[str, Any] | None = None,
    ) -> DueJourneyPage:
        """Query due journeys through DueIndex instead of scanning."""

        if not 0 <= shard < MONITOR_SHARDS:
            raise ValueError("Invalid monitoring shard.")

        if not 1 <= limit <= 100:
            raise ValueError("Invalid monitoring page size.")

        arguments = {
            "IndexName": "DueIndex",
            "KeyConditionExpression": (
                Key("monitor_pk").eq(f"ACTIVE#{shard:02d}")
                & Key("monitor_due_at").lte(now_epoch)
            ),
            "Limit": limit,
            "ProjectionExpression": "journey_id",
        }

        if cursor is not None:
            arguments["ExclusiveStartKey"] = cursor

        response = self.table.query(**arguments)

        return DueJourneyPage(
            journey_ids=tuple(item["journey_id"] for item in response.get("Items", [])),
            next_key=response.get("LastEvaluatedKey"),
        )

    def claim_due(
        self,
        journey_id: str,
        now_epoch: int,
        lease_seconds: int = 45,
    ) -> JourneyLease | None:
        """Claim a genuinely due journey for one monitoring worker."""

        if lease_seconds <= 0:
            raise ValueError("Lease duration must be positive.")

        lease_id = str(uuid4())
        expires_at = now_epoch + lease_seconds

        try:
            response = self.table.update_item(
                Key={"journey_id": journey_id},
                UpdateExpression=(
                    "SET lease_id = :lease, "
                    "lease_until_epoch = :expires, "
                    "monitor_due_at = :expires"
                ),
                ConditionExpression=(
                    "#status = :active "
                    "AND monitor_due_at <= :now "
                    "AND "
                    "(attribute_not_exists(lease_until_epoch) "
                    "OR lease_until_epoch <= :now)"
                ),
                ExpressionAttributeNames={
                    "#status": "status",
                },
                ExpressionAttributeValues={
                    ":active": "ACTIVE",
                    ":now": now_epoch,
                    ":lease": lease_id,
                    ":expires": expires_at,
                },
                ReturnValues="ALL_NEW",
            )
        except ClientError as error:
            if _conditional_failure(error):
                return None

            raise

        item = response["Attributes"]

        return JourneyLease(
            lease_id=lease_id,
            journey=_decode_journey(item),
            expires_at_epoch=expires_at,
            monitor_until_epoch=int(item["monitor_until_epoch"]),
        )

    def complete_monitor(
        self,
        lease: JourneyLease,
        updated: JourneyResponse,
        now_epoch: int,
        next_due_epoch: int | None,
    ) -> bool:
        """Commit monitoring results only for the current lease/version."""

        updated = JourneyResponse.model_validate_json(updated.model_dump_json())

        previous = lease.journey

        if updated.journey_id != previous.journey_id:
            raise ValueError("Journey identity cannot change.")

        if updated.version != previous.version + 1:
            raise ValueError("Invalid monitoring result version.")

        if updated.created_at != previous.created_at:
            raise ValueError("Journey creation time cannot change.")

        if updated.updated_at < previous.updated_at:
            raise ValueError("Journey update time moved backwards.")

        if (
            updated.connection_station != previous.connection_station
            or updated.passenger_profile != previous.passenger_profile
        ):
            raise ValueError("Monitoring cannot change passenger inputs.")

        excluded = {
            "scheduled_departure",
            "scheduled_arrival",
            "interchange_snapshot",
        }

        old_legs = [leg.model_dump(exclude=excluded) for leg in previous.legs]

        new_legs = [leg.model_dump(exclude=excluded) for leg in updated.legs]

        if old_legs != new_legs:
            raise ValueError("Monitoring cannot replace journey legs.")

        if (previous.data_mode.value == "REPLAY") != (
            updated.data_mode.value == "REPLAY"
        ):
            raise ValueError("Replay and live modes cannot be mixed.")

        if updated.status == JourneyStatus.CANCELLED:
            raise ValueError("Monitoring cannot cancel a journey.")

        if updated.status == JourneyStatus.ACTIVE:
            if (
                next_due_epoch is None
                or next_due_epoch <= now_epoch
                or next_due_epoch > lease.monitor_until_epoch
                or now_epoch >= lease.monitor_until_epoch
                or updated.next_evaluation_at is None
            ):
                raise ValueError("Invalid next monitoring deadline.")

        elif next_due_epoch is not None or updated.next_evaluation_at is not None:
            raise ValueError("Completed journey cannot remain scheduled.")

        updated = with_update_history(previous, updated)
        public = _encode_journey(updated)

        names = {
            "#current_version": "version",
            "#current_status": "status",
        }

        values = {
            ":lease": lease.lease_id,
            ":now": now_epoch,
            ":expected": previous.version,
            ":active": "ACTIVE",
        }

        assignments = []

        for index, (field, value) in enumerate(public.items()):
            if field == "journey_id":
                continue

            name = f"#field{index}"
            placeholder = f":value{index}"

            names[name] = field
            values[placeholder] = value

            assignments.append(f"{name} = {placeholder}")

        remove = [
            "lease_id",
            "lease_until_epoch",
        ]

        if updated.status == JourneyStatus.ACTIVE:
            assignments.append("monitor_due_at = :next_due")
            values[":next_due"] = next_due_epoch
        else:
            assignments.append("ttl_epoch = :ttl")
            values[":ttl"] = now_epoch + TERMINAL_RETENTION_SECONDS

            remove.extend(
                [
                    "monitor_pk",
                    "monitor_due_at",
                ]
            )

        expression = "SET " + ", ".join(assignments) + " REMOVE " + ", ".join(remove)

        try:
            self.table.update_item(
                Key={"journey_id": previous.journey_id},
                UpdateExpression=expression,
                ConditionExpression=(
                    "lease_id = :lease "
                    "AND lease_until_epoch > :now "
                    "AND #current_version = :expected "
                    "AND #current_status = :active"
                ),
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
        except ClientError as error:
            if _conditional_failure(error):
                return False

            raise

        return True

    def finish_expired(
        self,
        lease: JourneyLease,
        now_epoch: int,
    ) -> bool:
        """Stop monitoring after the maximum monitoring lifetime."""

        if now_epoch < lease.monitor_until_epoch:
            raise ValueError("Monitoring has not expired.")

        previous = lease.journey

        completed = previous.model_copy(
            update={
                "status": JourneyStatus.COMPLETED,
                "version": previous.version + 1,
                "updated_at": max(
                    previous.updated_at,
                    datetime.fromtimestamp(now_epoch, tz=UTC),
                ),
                "next_evaluation_at": None,
            }
        )

        return self.complete_monitor(
            lease,
            completed,
            now_epoch,
            next_due_epoch=None,
        )

    def get_creation_replay(
        self,
        journey_id: str,
        owner_token: str,
        request_hash: str,
        now_epoch: int,
    ) -> JourneyResponse | None:
        """Return the original response for an identical create request."""

        owner_hash = hash_owner_token(owner_token)

        response = self.table.get_item(
            Key={"journey_id": journey_id},
            ConsistentRead=True,
        )

        item = response.get("Item")

        if item is None:
            return None

        if not hmac.compare_digest(
            item.get("owner_hash", ""),
            owner_hash,
        ):
            return None

        ttl_epoch = item.get("ttl_epoch")

        if ttl_epoch is not None and int(ttl_epoch) <= now_epoch:
            return None

        if item.get("creation_request_hash") != request_hash:
            raise ValueError("Idempotency key reused with different input.")

        original = item.get("creation_response_json")

        if original is None:
            raise ValueError("Original creation response is unavailable.")

        return JourneyResponse.model_validate_json(original)

    def record_alert_publication(
        self,
        journey_id: str,
        expected_version: int,
        alert_id: str,
        publish_status: PublishStatus,
    ) -> bool:
        """Record delivery status without overwriting a newer assessment."""

        if publish_status not in (
            PublishStatus.PUBLISHED,
            PublishStatus.FAILED,
        ):
            raise ValueError("Invalid terminal alert status.")

        try:
            self.table.update_item(
                Key={"journey_id": journey_id},
                UpdateExpression=("SET latest_alert.publish_status = :publication"),
                ConditionExpression=(
                    "#version = :version "
                    "AND #status = :active "
                    "AND latest_alert.alert_id = :alert "
                    "AND latest_alert.publish_status = :pending"
                ),
                ExpressionAttributeNames={
                    "#version": "version",
                    "#status": "status",
                },
                ExpressionAttributeValues={
                    ":version": expected_version,
                    ":active": "ACTIVE",
                    ":alert": alert_id,
                    ":pending": "PENDING",
                    ":publication": publish_status.value,
                },
            )

        except ClientError as error:
            if _conditional_failure(error):
                return False

            raise

        return True
