"""Shared DynamoDB cache for dated railway runs."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from botocore.exceptions import ClientError

from backend.models.railway import TrainRunIdentity, TrainSnapshot

MAX_STOPS_BYTES = 240 * 1024
DEFAULT_RETENTION_SECONDS = 72 * 60 * 60


@dataclass(frozen=True)
class CachedRun:
    """Latest persisted information for a dated train run."""

    run_key: str
    revision: int
    snapshots: tuple[TrainSnapshot, ...]
    refresh_after_epoch: int
    last_success_at: datetime | None
    last_error_code: str | None


@dataclass(frozen=True)
class RefreshLease:
    """Exclusive, temporary permission to refresh a train run."""

    run: TrainRunIdentity
    lease_id: str
    revision: int
    expires_at_epoch: int
    previous: CachedRun


def live_run_key(run: TrainRunIdentity) -> str:
    return (
        f"LIVE#{run.train_number}"
        f"#{run.origin_start_date.isoformat()}"
    )


def stop_key(snapshot: TrainSnapshot) -> str:
    sequence = (
        snapshot.stop_sequence
        if snapshot.stop_sequence is not None
        else "UNKNOWN"
    )

    return f"{snapshot.station_code}#{sequence}"


def _utc_string(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=UTC).isoformat()


def _conditional_failure(error: ClientError) -> bool:
    return (
        error.response["Error"]["Code"]
        == "ConditionalCheckFailedException"
    )


def _decode_snapshot(snapshot: dict[str, Any]) -> TrainSnapshot:
    data = dict(snapshot)
    sequence = data.get("stop_sequence")

    if isinstance(sequence, Decimal):
        if sequence != sequence.to_integral_value():
            raise ValueError("Invalid stored station sequence.")

        data["stop_sequence"] = int(sequence)

    return TrainSnapshot.model_validate(data)


class DynamoTrainCacheRepository:
    """Persist observations and coordinate cache refresh ownership."""

    def __init__(self, table: Any) -> None:
        self.table = table

    def _decode(self, item: dict[str, Any]) -> CachedRun:
        last_success = item.get("last_success_at")

        return CachedRun(
            run_key=item["run_key"],
            revision=int(item.get("revision", 0)),
            snapshots=tuple(
                _decode_snapshot(snapshot)
                for snapshot in item.get("stops", {}).values()
            ),
            refresh_after_epoch=int(
                item.get("refresh_after_epoch", 0)
            ),
            last_success_at=(
                datetime.fromisoformat(last_success)
                if last_success
                else None
            ),
            last_error_code=item.get("last_error_code"),
        )

    def get(
        self,
        run: TrainRunIdentity,
        now_epoch: int,
    ) -> CachedRun | None:
        response = self.table.get_item(
            Key={"run_key": live_run_key(run)},
            ConsistentRead=True,
        )

        item = response.get("Item")

        if item is None:
            return None

        if int(item.get("ttl_epoch", 0)) <= now_epoch:
            return None

        return self._decode(item)

    def claim(
        self,
        run: TrainRunIdentity,
        now_epoch: int,
        lease_seconds: int = 45,
    ) -> RefreshLease | None:
        """Claim a due refresh without allowing duplicate workers."""

        if lease_seconds <= 0:
            raise ValueError("Lease duration must be positive.")

        lease_id = str(uuid4())
        expires_at = now_epoch + lease_seconds

        try:
            response = self.table.update_item(
                Key={"run_key": live_run_key(run)},
                UpdateExpression=(
                    "SET refresh_lease_id = :lease, "
                    "refresh_lease_until_epoch = :expires, "
                    "last_attempt_at = :attempt, "
                    "#rev = if_not_exists(#rev, :zero), "
                    "schema_version = :version, "
                    "ttl_epoch = if_not_exists(ttl_epoch, :ttl)"
                ),
                ConditionExpression=(
                    "(attribute_not_exists(refresh_lease_until_epoch) "
                    "OR refresh_lease_until_epoch <= :now) "
                    "AND "
                    "(attribute_not_exists(refresh_after_epoch) "
                    "OR refresh_after_epoch <= :now)"
                ),
                ExpressionAttributeNames={
                    "#rev": "revision",
                },
                ExpressionAttributeValues={
                    ":lease": lease_id,
                    ":expires": expires_at,
                    ":attempt": _utc_string(now_epoch),
                    ":now": now_epoch,
                    ":zero": 0,
                    ":version": 1,
                    ":ttl": now_epoch + DEFAULT_RETENTION_SECONDS,
                },
                ReturnValues="ALL_NEW",
            )
        except ClientError as error:
            if _conditional_failure(error):
                return None

            raise

        item = response["Attributes"]
        previous = self._decode(item)

        if int(item["ttl_epoch"]) <= now_epoch:
            previous = CachedRun(
                run_key=previous.run_key,
                revision=previous.revision,
                snapshots=(),
                refresh_after_epoch=0,
                last_success_at=None,
                last_error_code=None,
            )

        return RefreshLease(
            run=run,
            lease_id=lease_id,
            revision=previous.revision,
            expires_at_epoch=expires_at,
            previous=previous,
        )

    def complete(
        self,
        lease: RefreshLease,
        snapshots: tuple[TrainSnapshot, ...],
        now_epoch: int,
        refresh_after_epoch: int,
        ttl_epoch: int,
    ) -> bool:
        """Persist validated observations using a fenced lease."""

        if refresh_after_epoch < now_epoch:
            raise ValueError("Refresh deadline is in the past.")

        if ttl_epoch <= refresh_after_epoch:
            raise ValueError("Cache retention is too short.")

        if not snapshots:
            raise ValueError("Cannot commit an empty observation set.")

        stops: dict[str, Any] = {}

        for snapshot in snapshots:
            if (
                snapshot.train_number != lease.run.train_number
                or snapshot.origin_start_date
                != lease.run.origin_start_date
            ):
                raise ValueError("Snapshot belongs to another train run.")

            key = stop_key(snapshot)

            if key in stops:
                raise ValueError("Duplicate station observation.")

            stops[key] = snapshot.model_dump(mode="json")

        size = len(
            json.dumps(stops, separators=(",", ":")).encode("utf-8")
        )

        if size > MAX_STOPS_BYTES:
            raise ValueError("Train observations exceed cache size limit.")

        try:
            self.table.update_item(
                Key={"run_key": live_run_key(lease.run)},
                UpdateExpression=(
                    "SET #stops = :stops, "
                    "#rev = #rev + :one, "
                    "#source = :source, "
                    "last_success_at = :success, "
                    "refresh_after_epoch = :refresh, "
                    "ttl_epoch = :ttl "
                    "REMOVE refresh_lease_id, "
                    "refresh_lease_until_epoch, last_error_code"
                ),
                ConditionExpression=(
                    "refresh_lease_id = :lease "
                    "AND refresh_lease_until_epoch > :now "
                    "AND #rev = :expected"
                ),
                ExpressionAttributeNames={
                    "#stops": "stops",
                    "#rev": "revision",
                    "#source": "source",
                },
                ExpressionAttributeValues={
                    ":stops": stops,
                    ":one": 1,
                    ":source": "RAILRADAR",
                    ":success": _utc_string(now_epoch),
                    ":refresh": refresh_after_epoch,
                    ":ttl": ttl_epoch,
                    ":lease": lease.lease_id,
                    ":now": now_epoch,
                    ":expected": lease.revision,
                },
            )
        except ClientError as error:
            if _conditional_failure(error):
                return False

            raise

        return True

    def fail(
        self,
        lease: RefreshLease,
        error_code: str,
        now_epoch: int,
        retry_after_epoch: int,
    ) -> bool:
        """Record refresh failure while retaining cached observations."""

        if retry_after_epoch <= now_epoch:
            raise ValueError("Retry deadline must be in the future.")

        try:
            self.table.update_item(
                Key={"run_key": live_run_key(lease.run)},
                UpdateExpression=(
                    "SET last_error_code = :error, "
                    "refresh_after_epoch = :retry "
                    "REMOVE refresh_lease_id, "
                    "refresh_lease_until_epoch"
                ),
                ConditionExpression=(
                    "refresh_lease_id = :lease "
                    "AND refresh_lease_until_epoch > :now "
                    "AND #rev = :expected"
                ),
                ExpressionAttributeNames={
                    "#rev": "revision",
                },
                ExpressionAttributeValues={
                    ":error": error_code,
                    ":retry": retry_after_epoch,
                    ":lease": lease.lease_id,
                    ":now": now_epoch,
                    ":expected": lease.revision,
                },
            )
        except ClientError as error:
            if _conditional_failure(error):
                return False

            raise

        return True
