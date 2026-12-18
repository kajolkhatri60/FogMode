from datetime import UTC, datetime

from backend.models.assessment import RiskLevel
from backend.services.dynamic_replay import (
    ReplayScenarioId,
    build_replay_steps,
    evaluate_replay_step,
)


def test_all_five_dynamic_replay_scenarios() -> None:
    base_now = datetime(2026, 12, 18, 11, 0, tzinfo=UTC)

    # 1. Delay escalation: NORMAL -> HIGH_RISK
    steps = build_replay_steps(ReplayScenarioId.DELAY_ESCALATION, base_now)
    _, a0 = evaluate_replay_step(ReplayScenarioId.DELAY_ESCALATION, 0, base_now)
    _, a1 = evaluate_replay_step(ReplayScenarioId.DELAY_ESCALATION, 1, base_now)
    assert len(steps) == 2
    assert a0.risk_level == RiskLevel.NORMAL
    assert a1.risk_level in (RiskLevel.HIGH_RISK, RiskLevel.LIKELY_INFEASIBLE)
    assert a0.miss_probability is None and a1.miss_probability is None

    # 2. Platform change increases transfer & escalates
    step_p0, p0 = evaluate_replay_step(ReplayScenarioId.PLATFORM_CHANGE, 0, base_now)
    step_p1, p1 = evaluate_replay_step(ReplayScenarioId.PLATFORM_CHANGE, 1, base_now)
    assert not step_p0.platform_changed and step_p1.platform_changed
    assert p0.risk_level == RiskLevel.NORMAL
    assert p1.risk_level in (RiskLevel.HIGH_RISK, RiskLevel.LIKELY_INFEASIBLE)

    # 3. Stale/missing evidence -> UNKNOWN
    _, s0 = evaluate_replay_step(ReplayScenarioId.STALE_UNCERTAINTY, 0, base_now)
    assert s0.risk_level == RiskLevel.UNKNOWN

    # 4. Connecting delay recovery: HIGH_RISK/LIKELY_INFEASIBLE -> NORMAL
    _, r0 = evaluate_replay_step(ReplayScenarioId.CONNECTING_RECOVERY, 0, base_now)
    _, r1 = evaluate_replay_step(ReplayScenarioId.CONNECTING_RECOVERY, 1, base_now)
    assert r0.risk_level in (RiskLevel.HIGH_RISK, RiskLevel.LIKELY_INFEASIBLE)
    assert r1.risk_level == RiskLevel.NORMAL

    # 5. Infeasible Plan B
    step_b, b0 = evaluate_replay_step(ReplayScenarioId.INFEASIBLE_PLAN_B, 0, base_now)
    assert step_b.plan_b_recommended
    assert b0.risk_level == RiskLevel.LIKELY_INFEASIBLE
