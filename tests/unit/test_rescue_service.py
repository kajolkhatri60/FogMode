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
        journey.assessment.risk_level
        in (RiskLevel.HIGH_RISK, RiskLevel.LIKELY_INFEASIBLE)
    )
    assert len(plan.options) >= 2
    assert plan.options[0].feasible is True
    assert "not verified" in plan.disclaimer.lower()


def test_alternative_identity_is_bound_to_journey_version():
    from backend.services.rescue_service import alternative_option_id

    journey = JourneyResponse.model_validate_json(
        Path("data/scenarios/journey_high_risk.json").read_text()
    )

    departure = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    arrival = departure + timedelta(hours=3)

    def option_id(current, train_number):
        return alternative_option_id(
            current,
            train_number,
            "KYN",
            "BBB",
            departure,
            arrival,
        )

    original = option_id(journey, "90001")

    assert original == option_id(journey, "90001")
    assert original != option_id(journey, "90002")

    updated = journey.model_copy(update={"version": journey.version + 1})

    assert original != option_id(updated, "90001")


def test_rescue_response_exposes_version_and_mode():
    journey = JourneyResponse.model_validate_json(
        Path("data/scenarios/journey_high_risk.json").read_text()
    )

    plan = build_rescue_plan(
        journey,
        now=datetime(2026, 12, 18, 12, 0, tzinfo=UTC),
    )

    assert plan.journey_version == journey.version
    assert plan.data_mode == journey.data_mode
    assert plan.ticket_availability_verified is False
