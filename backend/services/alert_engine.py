"""Deduplicated SNS alert engine for FogMode journey risk transitions."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from uuid import uuid4

from backend.models.assessment import RiskLevel
from backend.models.dashboard import AlertSummary, JourneyResponse, PublishStatus


class SnsPublisher(Protocol):
    """Minimal SNS publish contract for production and test injection."""

    def publish(self, **kwargs: object) -> dict[str, object]:
        """Publish a message to an SNS topic."""


@dataclass(frozen=True)
class AlertPublishOutcome:
    """Result of evaluating and optionally publishing a journey alert."""

    published: bool
    alert_key: str
    summary: AlertSummary
    suppression_reason: str | None = None


def build_alert_key(
    journey: JourneyResponse,
    *,
    platform_changed: bool = False,
) -> str:
    """Build a deterministic dedup key scoped to journey, version, risk, and trigger."""
    trigger = "PLATFORM" if platform_changed else "RISK"
    raw = (
        f"{journey.journey_id}|v{journey.version}|"
        f"{journey.assessment.risk_level.value}|{trigger}"
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"alert_{digest}"


def _is_actionable_risk(level: RiskLevel) -> bool:
    return level in {
        RiskLevel.HIGH_RISK,
        RiskLevel.LIKELY_INFEASIBLE,
    }


class AlertEngine:
    """Evaluate state transitions and publish deduplicated SNS notifications."""

    def __init__(
        self,
        *,
        sns_client: SnsPublisher | None = None,
        topic_arn: str | None = None,
        enabled: bool = False,
        cooldown_minutes: int = 15,
    ) -> None:
        if cooldown_minutes < 0:
            raise ValueError("cooldown_minutes must be non-negative")
        self.sns_client = sns_client
        self.topic_arn = topic_arn
        self.enabled = enabled
        self.cooldown_minutes = cooldown_minutes
        self._last_sent_at_by_journey: dict[str, datetime] = {}
        self._seen_keys: set[str] = set()

    def evaluate_and_publish(
        self,
        journey: JourneyResponse,
        *,
        now: datetime,
        previous_risk_level: RiskLevel | None = None,
        platform_changed: bool = False,
    ) -> AlertPublishOutcome:
        assessment = journey.assessment
        current_level = assessment.risk_level
        alert_key = build_alert_key(journey, platform_changed=platform_changed)

        message = (
            f"Journey {journey.journey_id} ({journey.connection_station}): "
            f"{current_level.value} (buffer={assessment.buffer_seconds}s, "
            f"action={assessment.recommended_action.value})."
        )

        if current_level == RiskLevel.UNKNOWN:
            summary = AlertSummary(
                alert_id=alert_key,
                assessment_id=assessment.assessment_id,
                type="RISK_UNKNOWN",
                risk_level=current_level,
                message="Evidence insufficient for risk alert.",
                created_at=now,
                publish_status=PublishStatus.SUPPRESSED,
            )
            return AlertPublishOutcome(
                published=False,
                alert_key=alert_key,
                summary=summary,
                suppression_reason="UNKNOWN_RISK",
            )

        state_changed = previous_risk_level != current_level
        if not _is_actionable_risk(current_level) and not platform_changed:
            summary = AlertSummary(
                alert_id=alert_key,
                assessment_id=assessment.assessment_id,
                type="RISK_NORMAL",
                risk_level=current_level,
                message=message,
                created_at=now,
                publish_status=PublishStatus.SUPPRESSED,
            )
            return AlertPublishOutcome(
                published=False,
                alert_key=alert_key,
                summary=summary,
                suppression_reason="NON_ACTIONABLE_STATE",
            )

        if alert_key in self._seen_keys and not platform_changed:
            summary = AlertSummary(
                alert_id=alert_key,
                assessment_id=assessment.assessment_id,
                type="PLATFORM_CHANGE" if platform_changed else "RISK_ESCALATION",
                risk_level=current_level,
                message=message,
                created_at=now,
                publish_status=PublishStatus.SUPPRESSED,
            )
            return AlertPublishOutcome(
                published=False,
                alert_key=alert_key,
                summary=summary,
                suppression_reason="DUPLICATE_KEY",
            )

        last_sent = self._last_sent_at_by_journey.get(journey.journey_id)
        if (
            not state_changed
            and not platform_changed
            and last_sent is not None
            and (now - last_sent) < timedelta(minutes=self.cooldown_minutes)
        ):
            summary = AlertSummary(
                alert_id=alert_key,
                assessment_id=assessment.assessment_id,
                type="RISK_ESCALATION",
                risk_level=current_level,
                message=message,
                created_at=now,
                publish_status=PublishStatus.SUPPRESSED,
            )
            return AlertPublishOutcome(
                published=False,
                alert_key=alert_key,
                summary=summary,
                suppression_reason="COOLDOWN_ACTIVE",
            )

        if not self.enabled or not self.topic_arn or self.sns_client is None:
            summary = AlertSummary(
                alert_id=alert_key,
                assessment_id=assessment.assessment_id,
                type="PLATFORM_CHANGE" if platform_changed else "RISK_ESCALATION",
                risk_level=current_level,
                message=message,
                created_at=now,
                publish_status=PublishStatus.SUPPRESSED,
            )
            return AlertPublishOutcome(
                published=False,
                alert_key=alert_key,
                summary=summary,
                suppression_reason="ALERTS_DISABLED_OR_UNCONFIGURED",
            )

        payload = {
            "event": "fogmode.journey.alert",
            "alert_id": alert_key,
            "journey_id": journey.journey_id,
            "version": journey.version,
            "connection_station": journey.connection_station,
            "data_mode": journey.data_mode.value,
            "risk_level": current_level.value,
            "assessment_id": assessment.assessment_id,
            "buffer_seconds": assessment.buffer_seconds,
            "recommended_action": assessment.recommended_action.value,
            "platform_changed": platform_changed,
            "message": message,
            "evaluated_at": now.isoformat(),
        }

        try:
            self.sns_client.publish(
                TopicArn=self.topic_arn,
                Message=json.dumps(payload),
                MessageAttributes={
                    "risk_level": {
                        "DataType": "String",
                        "StringValue": current_level.value,
                    },
                    "data_mode": {
                        "DataType": "String",
                        "StringValue": journey.data_mode.value,
                    },
                },
            )
        except Exception:  # noqa: BLE001
            summary = AlertSummary(
                alert_id=f"alert_{uuid4().hex[:12]}",
                assessment_id=assessment.assessment_id,
                type="PLATFORM_CHANGE" if platform_changed else "RISK_ESCALATION",
                risk_level=current_level,
                message=message,
                created_at=now,
                publish_status=PublishStatus.FAILED,
            )
            return AlertPublishOutcome(
                published=False,
                alert_key=alert_key,
                summary=summary,
                suppression_reason="SNS_PUBLISH_FAILED",
            )

        self._seen_keys.add(alert_key)
        self._last_sent_at_by_journey[journey.journey_id] = now

        summary = AlertSummary(
            alert_id=alert_key,
            assessment_id=assessment.assessment_id,
            type="PLATFORM_CHANGE" if platform_changed else "RISK_ESCALATION",
            risk_level=current_level,
            message=message,
            created_at=now,
            publish_status=PublishStatus.PUBLISHED,
        )
        return AlertPublishOutcome(
            published=True,
            alert_key=alert_key,
            summary=summary,
            suppression_reason=None,
        )
