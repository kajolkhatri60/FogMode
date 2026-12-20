"""Durable alert staging and SNS delivery for monitored journeys."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from botocore.exceptions import ClientError

from backend.models.assessment import RiskLevel
from backend.models.dashboard import (
    AlertSummary,
    JourneyResponse,
    PublishStatus,
)
from backend.models.railway import Freshness
from backend.services.alert_engine import build_alert_key

ACTIONABLE_RISKS = {
    RiskLevel.HIGH_RISK,
    RiskLevel.LIKELY_INFEASIBLE,
}

ALERT_RETENTION_SECONDS = 7 * 24 * 60 * 60

VERIFICATION_COOLDOWN_SECONDS = 15 * 60

UNRELIABLE_EVIDENCE_CODES = {
    "STALE_DATA",
    "FRESHNESS_UNKNOWN",
    "PROVENANCE_UNKNOWN",
    "LIVE_EVIDENCE_UNVERIFIED",
    "SCHEDULE_ONLY",
    "SERVICE_DAYS_UNVERIFIED",
    "PLATFORM_UNKNOWN",
    "TIMING_UNKNOWN",
    "TRANSFER_UNKNOWN",
}


def needs_verification_warning(
    journey: JourneyResponse,
    now: datetime,
) -> bool:
    """Warn when uncertainty becomes relevant to an imminent transfer."""

    assessment = journey.assessment

    unreliable = assessment.risk_level == RiskLevel.UNKNOWN or any(
        reason.code in UNRELIABLE_EVIDENCE_CODES for reason in assessment.reasons
    )

    if not unreliable:
        return False

    # Replay runs on its own simulated railway clock.
    evaluation_now = (
        assessment.evaluated_at if journey.data_mode.value == "REPLAY" else now
    )

    departure = assessment.outbound_departure or journey.legs[1].scheduled_departure

    remaining_seconds = (departure - evaluation_now).total_seconds()

    # Give passengers requiring longer transfers earlier notice.
    transfer_seconds = assessment.transfer.max_seconds or 0

    warning_window = min(
        90 * 60,
        max(30 * 60, transfer_seconds + 15 * 60),
    )

    return -900 <= remaining_seconds <= warning_window


def reported_platform_changed(
    previous: JourneyResponse,
    updated: JourneyResponse,
) -> bool:
    """Detect material platform changes supported by fresh evidence."""

    for old_leg, new_leg in zip(
        previous.legs,
        updated.legs,
        strict=True,
    ):
        old = old_leg.interchange_snapshot
        new = new_leg.interchange_snapshot

        if (
            old is not None
            and new is not None
            and old.platform is not None
            and new.platform is not None
            and new.freshness == Freshness.FRESH
            and old.platform != new.platform
        ):
            return True

    return False


class PersistentMonitorAlerts:
    """Stage alerts and reserve publication attempts in DynamoDB."""

    def __init__(
        self,
        *,
        activity_table: Any,
        sns_client: Any,
        topic_arn: str,
    ) -> None:
        if not topic_arn:
            raise ValueError("SNS topic ARN is required.")

        self.activity_table = activity_table
        self.sns_client = sns_client
        self.topic_arn = topic_arn

    def stage(
        self,
        previous: JourneyResponse,
        updated: JourneyResponse,
        now: datetime,
    ) -> JourneyResponse:
        """Attach a durable pending notification to an evaluation."""

        latest = previous.latest_alert

        if latest is not None and latest.publish_status == PublishStatus.PENDING:
            return updated.model_copy(update={"latest_alert": latest})

        current = updated.assessment.risk_level
        old_risk = previous.assessment.risk_level

        platform_changed = reported_platform_changed(
            previous,
            updated,
        )

        risk_alert = current in ACTIONABLE_RISKS and (
            latest is None or latest.risk_level != current or current != old_risk
        )

        verification_alert = needs_verification_warning(
            updated,
            now,
        )

        if (
            verification_alert
            and latest is not None
            and latest.type == "EVIDENCE_VERIFICATION"
            and (now - latest.created_at).total_seconds()
            < VERIFICATION_COOLDOWN_SECONDS
        ):
            verification_alert = False

        if not risk_alert and not platform_changed and not verification_alert:
            return updated

        alert_id = build_alert_key(
            updated,
            platform_changed=platform_changed,
        )

        if platform_changed:
            message = (
                "A newly reported platform differs from the "
                "previous update. Verify station announcements "
                "and review your transfer route."
            )
        elif verification_alert and not risk_alert:
            message = (
                "Your connection is approaching, but current railway "
                "or transfer information cannot be confirmed. "
                "Verify station announcements and prepare an alternative."
            )
        elif current == RiskLevel.LIKELY_INFEASIBLE:
            message = (
                "Your connection is likely infeasible. "
                "Review alternative train services."
            )
        else:
            message = (
                "Your connection is at high risk. "
                "Prepare for the transfer and review rescue options."
            )

        alert = AlertSummary(
            alert_id=alert_id,
            assessment_id=updated.assessment.assessment_id,
            type=(
                "PLATFORM_CHANGE"
                if platform_changed
                else "RISK_ESCALATION"
                if risk_alert
                else "EVIDENCE_VERIFICATION"
            ),
            risk_level=current,
            message=message,
            created_at=now,
            publish_status=PublishStatus.PENDING,
        )

        return updated.model_copy(update={"latest_alert": alert})

    def dispatch(
        self,
        journey: JourneyResponse,
        now: datetime,
    ) -> PublishStatus:
        """Make at most one application-level SNS attempt per alert."""

        alert = journey.latest_alert

        if alert is None:
            return PublishStatus.SUPPRESSED

        if alert.publish_status != PublishStatus.PENDING:
            return alert.publish_status

        key = {
            "PK": f"ALERT#{journey.journey_id}",
            "SK": alert.alert_id,
        }

        now_epoch = int(now.timestamp())

        try:
            self.activity_table.put_item(
                Item={
                    **key,
                    "publish_status": "CLAIMED",
                    "claimed_at_epoch": now_epoch,
                    "ttl_epoch": (now_epoch + ALERT_RETENTION_SECONDS),
                },
                ConditionExpression="attribute_not_exists(PK)",
            )

        except ClientError as error:
            if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise

            existing = self.activity_table.get_item(
                Key=key,
                ConsistentRead=True,
            ).get("Item", {})

            status = existing.get("publish_status")

            if status in ("PUBLISHED", "FAILED"):
                return PublishStatus(status)

            claimed_at = int(existing.get("claimed_at_epoch", now_epoch))

            if now_epoch - claimed_at >= 120:
                # Delivery outcome is uncertain after interruption.
                # Do not resend and risk duplicate notification.
                return PublishStatus.FAILED

            return PublishStatus.PENDING

        payload = {
            "event": "fogmode.journey.alert",
            "alert_id": alert.alert_id,
            "journey_id": journey.journey_id,
            "data_mode": journey.data_mode.value,
            "risk_level": alert.risk_level.value,
            "type": alert.type,
            "message": alert.message,
            "assessment_id": alert.assessment_id,
            "created_at": alert.created_at.isoformat(),
        }

        try:
            self.sns_client.publish(
                TopicArn=self.topic_arn,
                Message=json.dumps(payload),
            )
            status = PublishStatus.PUBLISHED

        except (ClientError, RuntimeError):
            status = PublishStatus.FAILED

        self.activity_table.update_item(
            Key=key,
            UpdateExpression="SET publish_status = :status",
            ExpressionAttributeValues={
                ":status": status.value,
            },
        )

        return status
