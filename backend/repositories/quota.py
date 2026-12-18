"""Distributed railway-provider quota reservation using DynamoDB."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import ClientError


@dataclass(frozen=True)
class QuotaPolicy:
    """Explicit provider billing window and application limits."""

    period_start: datetime
    period_end: datetime
    period_limit: int = 500
    minute_limit: int = 30
    minimum_gap_ms: int = 2100

    def __post_init__(self) -> None:
        if (
            self.period_start.utcoffset() is None
            or self.period_end.utcoffset() is None
        ):
            raise ValueError("Billing window must be timezone-aware.")

        if self.period_end <= self.period_start:
            raise ValueError("Invalid billing window.")

        if not 1 <= self.period_limit <= 500:
            raise ValueError("Invalid billing-period allowance.")

        if not 1 <= self.minute_limit <= 30:
            raise ValueError("Invalid per-minute allowance.")

        if self.minimum_gap_ms < 2100:
            raise ValueError("Request pacing is too aggressive.")

    @property
    def effective_gap_ms(self) -> int:
        return max(
            self.minimum_gap_ms,
            60_000 // self.minute_limit + 1,
        )


class DynamoQuotaRepository:
    """Shared atomic quota ledger for concurrent backend workers."""

    def __init__(
        self,
        dynamodb_client: Any,
        table_name: str,
        policy: QuotaPolicy,
    ) -> None:
        self.client = dynamodb_client
        self.table_name = table_name
        self.policy = policy

    def _key(self, sort_key: str) -> dict[str, Any]:
        return {
            "PK": {"S": "QUOTA#railradar"},
            "SK": {"S": sort_key},
        }

    def _counter_update(
        self,
        sort_key: str,
        limit: int,
        window_end_epoch: int,
    ) -> dict[str, Any]:
        return {
            "Update": {
                "TableName": self.table_name,
                "Key": self._key(sort_key),
                "UpdateExpression": (
                    "SET reserved_count = "
                    "if_not_exists(reserved_count, :zero) + :one, "
                    "quota_limit = :limit, "
                    "window_end_epoch = :window_end, "
                    "ttl_epoch = :ttl, "
                    "entity_type = :entity, "
                    "schema_version = :version"
                ),
                "ConditionExpression": (
                    "attribute_not_exists(reserved_count) "
                    "OR reserved_count < :limit"
                ),
                "ExpressionAttributeValues": {
                    ":zero": {"N": "0"},
                    ":one": {"N": "1"},
                    ":limit": {"N": str(limit)},
                    ":window_end": {"N": str(window_end_epoch)},
                    ":ttl": {
                        "N": str(window_end_epoch + 172800)
                    },
                    ":entity": {"S": "PROVIDER_QUOTA"},
                    ":version": {"N": "1"},
                },
            }
        }

    def _pacer_update(self, now_ms: int) -> dict[str, Any]:
        next_allowed = now_ms + self.policy.effective_gap_ms

        return {
            "Update": {
                "TableName": self.table_name,
                "Key": self._key("PACER"),
                "UpdateExpression": (
                    "SET next_allowed_epoch_ms = :next, "
                    "entity_type = :entity, "
                    "schema_version = :version"
                ),
                "ConditionExpression": (
                    "attribute_not_exists(next_allowed_epoch_ms) "
                    "OR next_allowed_epoch_ms <= :now"
                ),
                "ExpressionAttributeValues": {
                    ":now": {"N": str(now_ms)},
                    ":next": {"N": str(next_allowed)},
                    ":entity": {"S": "PROVIDER_PACER"},
                    ":version": {"N": "1"},
                },
            }
        }

    def reserve(self, now: datetime | None = None) -> bool:
        """Reserve one provider attempt before calling RailRadar."""

        current = now if now is not None else datetime.now(UTC)

        if current.utcoffset() is None:
            raise ValueError("Reservation time must be timezone-aware.")

        if not (
            self.policy.period_start
            <= current
            < self.policy.period_end
        ):
            return False

        now_epoch = int(current.timestamp())
        now_ms = int(current.timestamp() * 1000)

        period_start = int(self.policy.period_start.timestamp())
        period_end = int(self.policy.period_end.timestamp())

        minute_start = (now_epoch // 60) * 60

        period_key = f"PERIOD#{period_start}#{period_end}"
        minute_key = f"MINUTE#{minute_start}"

        transaction = [
            self._counter_update(
                period_key,
                self.policy.period_limit,
                period_end,
            ),
            self._counter_update(
                minute_key,
                self.policy.minute_limit,
                minute_start + 60,
            ),
            self._pacer_update(now_ms),
        ]

        try:
            self.client.transact_write_items(
                TransactItems=transaction,
            )
        except ClientError as error:
            code = error.response["Error"]["Code"]

            if code == "TransactionCanceledException":
                reasons = error.response.get(
                    "CancellationReasons", []
                )

                reason_codes = {
                    reason.get("Code") for reason in reasons
                }

                expected_codes = {
                    None,
                    "None",
                    "ConditionalCheckFailed",
                    "TransactionConflict",
                }

                if reasons and reason_codes <= expected_codes:
                    return False

            raise

        return True

    def defer_until(self, deadline: datetime) -> bool:
        """Extend the global provider cooldown without shortening it."""

        if deadline.utcoffset() is None:
            raise ValueError("Cooldown deadline must be timezone-aware.")

        deadline_ms = int(deadline.timestamp() * 1000)

        try:
            self.client.update_item(
                TableName=self.table_name,
                Key=self._key("PACER"),
                UpdateExpression=(
                    "SET next_allowed_epoch_ms = :deadline, "
                    "entity_type = :entity, "
                    "schema_version = :version"
                ),
                ConditionExpression=(
                    "attribute_not_exists(next_allowed_epoch_ms) "
                    "OR next_allowed_epoch_ms < :deadline"
                ),
                ExpressionAttributeValues={
                    ":deadline": {"N": str(deadline_ms)},
                    ":entity": {"S": "PROVIDER_PACER"},
                    ":version": {"N": "1"},
                },
            )
        except ClientError as error:
            if (
                error.response["Error"]["Code"]
                == "ConditionalCheckFailedException"
            ):
                return False

            raise

        return True
