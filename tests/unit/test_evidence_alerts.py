from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock

from backend.models.assessment import RiskLevel
from backend.models.dashboard import JourneyResponse, PublishStatus
from backend.services.monitor_alerts import (
    PersistentMonitorAlerts,
    needs_verification_warning,
)


def load_journey(name: str) -> JourneyResponse:
    path = Path("data/scenarios") / f"journey_{name}.json"

    return JourneyResponse.model_validate_json(path.read_text())


def alert_engine():
    return PersistentMonitorAlerts(
        activity_table=MagicMock(),
        sns_client=MagicMock(),
        topic_arn="arn:aws:sns:ap-southeast-2:123456789012:demo",
    )


def unknown_journey(minutes_before_departure: int):
    journey = load_journey("unknown")

    departure = journey.legs[1].scheduled_departure
    now = departure - timedelta(minutes=minutes_before_departure)

    assessment = journey.assessment.model_copy(update={"evaluated_at": now})

    return journey.model_copy(
        update={
            "assessment": assessment,
            "latest_alert": None,
        }
    )


def test_unknown_risk_near_departure_requires_warning():
    journey = unknown_journey(15)

    assert needs_verification_warning(
        journey,
        journey.assessment.evaluated_at,
    )


def test_uncertain_journey_far_from_departure_does_not_spam():
    journey = unknown_journey(180)

    assert not needs_verification_warning(
        journey,
        journey.assessment.evaluated_at,
    )


def test_verification_warning_preserves_unknown_risk():
    previous = unknown_journey(15)

    updated = previous.model_copy(update={"version": previous.version + 1})

    result = alert_engine().stage(
        previous,
        updated,
        updated.assessment.evaluated_at,
    )

    assert result.latest_alert is not None
    assert result.latest_alert.type == "EVIDENCE_VERIFICATION"
    assert result.latest_alert.publish_status == PublishStatus.PENDING

    assert result.assessment.risk_level == RiskLevel.UNKNOWN
    assert result.assessment.miss_probability is None


def test_verification_warning_is_not_repeated_immediately():
    previous = unknown_journey(15)

    updated = previous.model_copy(update={"version": previous.version + 1})

    engine = alert_engine()
    now = updated.assessment.evaluated_at

    first = engine.stage(
        previous,
        updated,
        now,
    )

    assert first.latest_alert is not None

    first = first.model_copy(
        update={
            "latest_alert": first.latest_alert.model_copy(
                update={
                    "publish_status": PublishStatus.PUBLISHED,
                }
            )
        }
    )

    next_journey = first.model_copy(update={"version": first.version + 1})

    result = engine.stage(
        first,
        next_journey,
        now + timedelta(minutes=1),
    )

    assert result.latest_alert is not None

    assert result.latest_alert.alert_id == first.latest_alert.alert_id


def test_expired_connection_does_not_generate_verification_alert():
    journey = unknown_journey(-60)

    assert not needs_verification_warning(
        journey,
        journey.assessment.evaluated_at,
    )


def test_reliable_normal_journey_does_not_generate_warning():
    journey = load_journey("normal")

    assert not needs_verification_warning(
        journey,
        journey.assessment.evaluated_at,
    )
