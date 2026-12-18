from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.models.assessment import RiskLevel
from backend.models.dashboard import JourneyResponse
from backend.services.rescue_service import build_rescue_plan


def test_rescue_plan_marks_ticket_unverified_and_ranks_feasible() -> None:
    fixture = Path("data/scenarios/journey_high_risk.json")
    journey = JourneyResponse.model_validate_json(fixture.read_text(encoding="utf-8"))
    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)

    plan = build_rescue_plan(
        journey,
        now=now,
        alternate_trains=[
            (
                "12951",
                journey.connection_station,
                journey.legs[1].to_station,
                now + timedelta(hours=2),
                now + timedelta(hours=5),
                3600,
            )
        ],
    )

    assert plan.ticket_availability_verified is False
    assert plan.recommended is (
        journey.assessment.risk_level in (RiskLevel.HIGH_RISK, RiskLevel.LIKELY_INFEASIBLE)
    )
    assert len(plan.options) >= 2
    assert plan.options[0].feasible is True
    assert "not verified" in plan.disclaimer.lower()
