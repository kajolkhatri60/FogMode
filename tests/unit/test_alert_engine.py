from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

from backend.models.assessment import RiskLevel
from backend.models.dashboard import JourneyResponse, PublishStatus
from backend.services.alert_engine import AlertEngine


def _load_sample_journey(*, version: int = 2, risk_level: RiskLevel = RiskLevel.HIGH_RISK) -> JourneyResponse:
    fixture = Path("data/scenarios/journey_high_risk.json")
    journey = JourneyResponse.model_validate_json(fixture.read_text(encoding="utf-8"))
    updated_assessment = journey.assessment.model_copy(update={"risk_level": risk_level})
    return journey.model_copy(update={"version": version, "assessment": updated_assessment})


def test_alert_engine_suppresses_when_disabled() -> None:
    sns = MagicMock()
    engine = AlertEngine(sns_client=sns, topic_arn="arn:aws:sns:ap-southeast-2:123:fog", enabled=False)
    journey = _load_sample_journey(risk_level=RiskLevel.HIGH_RISK)
    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)

    outcome = engine.evaluate_and_publish(journey, now=now, previous_risk_level=RiskLevel.NORMAL)
    assert not outcome.published
    assert outcome.summary.publish_status == PublishStatus.SUPPRESSED
    assert outcome.suppression_reason == "ALERTS_DISABLED_OR_UNCONFIGURED"
    sns.publish.assert_not_called()


def test_alert_engine_publishes_and_deduplicates() -> None:
    sns = MagicMock()
    engine = AlertEngine(
        sns_client=sns,
        topic_arn="arn:aws:sns:ap-southeast-2:123:fog",
        enabled=True,
        cooldown_minutes=15,
    )
    journey = _load_sample_journey(version=2, risk_level=RiskLevel.HIGH_RISK)
    t0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)

    first = engine.evaluate_and_publish(journey, now=t0, previous_risk_level=RiskLevel.NORMAL)
    assert first.published
    assert first.summary.publish_status == PublishStatus.PUBLISHED
    assert sns.publish.call_count == 1

    duplicate = engine.evaluate_and_publish(journey, now=t0 + timedelta(minutes=2), previous_risk_level=RiskLevel.HIGH_RISK)
    assert not duplicate.published
    assert duplicate.summary.publish_status == PublishStatus.SUPPRESSED
    assert sns.publish.call_count == 1


def test_alert_engine_suppresses_unknown_and_handles_sns_failure() -> None:
    sns = MagicMock()
    sns.publish.side_effect = RuntimeError("sns down")
    engine = AlertEngine(sns_client=sns, topic_arn="arn:aws:sns:ap-southeast-2:123:fog", enabled=True)
    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)

    unknown = engine.evaluate_and_publish(_load_sample_journey(risk_level=RiskLevel.UNKNOWN), now=now)
    assert not unknown.published
    assert unknown.suppression_reason == "UNKNOWN_RISK"

    failed = engine.evaluate_and_publish(_load_sample_journey(version=3, risk_level=RiskLevel.LIKELY_INFEASIBLE), now=now)
    assert not failed.published
    assert failed.summary.publish_status == PublishStatus.FAILED
