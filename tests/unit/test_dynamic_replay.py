from datetime import UTC, datetime

from backend.models.assessment import EvidenceQuality, RiskLevel
from backend.services.dynamic_replay import (
    ReplayScenarioId,
    build_replay_steps,
    evaluate_replay_step,
    scenario_expected_risk_levels,
)

BASE = datetime(2026, 12, 18, 11, 0, tzinfo=UTC)


def test_all_five_dynamic_replay_scenarios() -> None:
    expected = {
        ReplayScenarioId.DELAY_ESCALATION: [
            RiskLevel.CAUTION,
            RiskLevel.HIGH_RISK,
        ],
        ReplayScenarioId.PLATFORM_CHANGE: [
            RiskLevel.CAUTION,
            RiskLevel.HIGH_RISK,
        ],
        ReplayScenarioId.STALE_UNCERTAINTY: [
            RiskLevel.UNKNOWN,
        ],
        ReplayScenarioId.CONNECTING_RECOVERY: [
            RiskLevel.HIGH_RISK,
            RiskLevel.CAUTION,
        ],
        ReplayScenarioId.INFEASIBLE_PLAN_B: [
            RiskLevel.LIKELY_INFEASIBLE,
        ],
    }

    assert scenario_expected_risk_levels() == expected

    for scenario, levels in expected.items():
        assert len(build_replay_steps(scenario, BASE)) == len(levels)

        for index, level in enumerate(levels):
            step, assessment = evaluate_replay_step(
                scenario,
                index,
                BASE,
            )

            assert assessment.risk_level == level
            assert assessment.miss_probability is None
            assert assessment.evidence_quality != EvidenceQuality.SUFFICIENT

            assert "REPLAY_ASSUMPTIONS" in {
                reason.code for reason in assessment.reasons
            }

            assert step.plan_b_recommended == (
                level in (
                    RiskLevel.HIGH_RISK,
                    RiskLevel.LIKELY_INFEASIBLE,
                )
            )


def test_delay_changes_prediction_not_timetable() -> None:
    first, second = build_replay_steps(
        ReplayScenarioId.DELAY_ESCALATION,
        BASE,
    )

    a0 = first.ev_in.snapshot
    a1 = second.ev_in.snapshot
    d0 = first.ev_out.snapshot
    d1 = second.ev_out.snapshot

    assert a0.scheduled_arrival == a1.scheduled_arrival
    assert a1.expected_arrival > a0.expected_arrival
    assert d0.expected_departure == d1.expected_departure


def test_platform_change_isolates_transfer_duration() -> None:
    step0, before = evaluate_replay_step(
        ReplayScenarioId.PLATFORM_CHANGE,
        0,
        BASE,
    )

    step1, after = evaluate_replay_step(
        ReplayScenarioId.PLATFORM_CHANGE,
        1,
        BASE,
    )

    assert not step0.platform_changed
    assert step1.platform_changed

    assert step0.ev_out.snapshot.platform != step1.ev_out.snapshot.platform
    assert before.available_seconds == after.available_seconds
    assert after.transfer.estimate_seconds > before.transfer.estimate_seconds
    assert after.buffer_seconds < before.buffer_seconds

    assert "PLATFORM_CHANGED" in {
        reason.code for reason in after.reasons
    }


def test_recovery_changes_departure_not_schedule() -> None:
    first, second = build_replay_steps(
        ReplayScenarioId.CONNECTING_RECOVERY,
        BASE,
    )

    d0 = first.ev_out.snapshot
    d1 = second.ev_out.snapshot

    assert d0.scheduled_departure == d1.scheduled_departure
    assert d1.expected_departure > d0.expected_departure

    _, before = evaluate_replay_step(
        ReplayScenarioId.CONNECTING_RECOVERY,
        0,
        BASE,
    )

    _, after = evaluate_replay_step(
        ReplayScenarioId.CONNECTING_RECOVERY,
        1,
        BASE,
    )

    assert after.buffer_seconds > before.buffer_seconds
