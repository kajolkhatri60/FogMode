"""Test meaningful and bounded journey update history."""

from datetime import timedelta
from pathlib import Path

from backend.models.assessment import RiskLevel
from backend.models.dashboard import JourneyResponse
from backend.services.journey_updates import with_update_history


def base():
    return JourneyResponse.model_validate_json(
        Path("data/scenarios/journey_normal.json").read_text()
    )


def next_version(previous, **changes):
    return previous.model_copy(
        update={
            "version": previous.version + 1,
            "updated_at": previous.updated_at + timedelta(minutes=1),
            **changes,
        }
    )


def test_identical_reassessment_not_repeated():
    previous = base()

    updated = with_update_history(
        previous,
        next_version(previous),
    )

    assert len(updated.update_history) == 1

    later = with_update_history(
        updated,
        next_version(updated),
    )

    assert later.update_history == updated.update_history


def test_risk_transition_recorded():
    previous = base()

    assessment = previous.assessment.model_copy(
        update={"risk_level": RiskLevel.HIGH_RISK}
    )

    updated = with_update_history(
        previous,
        next_version(
            previous,
            assessment=assessment,
        ),
    )

    event = updated.update_history[-1]

    assert event.version == updated.version
    assert event.recorded_at == updated.updated_at
    assert event.risk_level == RiskLevel.HIGH_RISK

    assert "Connection outlook changed." in event.changes

    assert JourneyResponse.model_validate_json(updated.model_dump_json()) == updated


def test_history_is_bounded():
    current = base()

    for index in range(40):
        assessment = current.assessment.model_copy(
            update={
                "risk_level": (RiskLevel.CAUTION if index % 2 else RiskLevel.HIGH_RISK)
            }
        )

        current = with_update_history(
            current,
            next_version(
                current,
                assessment=assessment,
            ),
        )

    assert len(current.update_history) == 24

    assert current.update_history[-1].version == current.version
