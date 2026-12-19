from datetime import UTC, datetime

from backend.models.assessment import RiskLevel
from backend.services.dynamic_replay import (
    ReplayScenarioId,
    build_replay_steps,
    evaluate_replay_step,
)


def test_all_five_dynamic_replay_scenarios() -> None:
    base_now = datetime(2026, 12, 18, 11, 0, tzinfo=UTC)

    # 1. Delay escalation: CAUTION -> CAUTION (tighter buffer)
    # Note: REPLAY mode produces LIMITED quality, so best case is CAUTION (not NORMAL)
    # The delay reduces buffer but doesn't make it HIGH_RISK (buffer_max > 0)
    steps = build_replay_steps(ReplayScenarioId.DELAY_ESCALATION, base_now)
    _, a0 = evaluate_replay_step(ReplayScenarioId.DELAY_ESCALATION, 0, base_now)
    _, a1 = evaluate_replay_step(ReplayScenarioId.DELAY_ESCALATION, 1, base_now)
    assert len(steps) == 2
    assert a0.risk_level == RiskLevel.CAUTION  # REPLAY mode prevents NORMAL
    assert a1.risk_level == RiskLevel.CAUTION  # Buffer tightens but buffer_max > 0
    assert a0.buffer_seconds > a1.buffer_seconds  # Verify buffer degradation
    assert a0.miss_probability is None and a1.miss_probability is None

    # 2. Platform change increases transfer & escalates
    # REPLAY mode produces CAUTION (not NORMAL) for sufficient buffers
    # Platform change tightens buffer but buffer_max > 0 → still CAUTION
    step_p0, p0 = evaluate_replay_step(ReplayScenarioId.PLATFORM_CHANGE, 0, base_now)
    step_p1, p1 = evaluate_replay_step(ReplayScenarioId.PLATFORM_CHANGE, 1, base_now)
    assert not step_p0.platform_changed and step_p1.platform_changed
    assert p0.risk_level == RiskLevel.CAUTION  # REPLAY mode prevents NORMAL
    assert p1.risk_level == RiskLevel.CAUTION  # Buffer tightens but buffer_max > 0
    assert p0.buffer_seconds > p1.buffer_seconds  # Verify buffer degradation

    # 3. Stale/missing evidence -> UNKNOWN
    _, s0 = evaluate_replay_step(ReplayScenarioId.STALE_UNCERTAINTY, 0, base_now)
    assert s0.risk_level == RiskLevel.UNKNOWN

    # 4. Connecting delay recovery: CAUTION -> CAUTION (improved buffer)
    # REPLAY mode produces CAUTION (not NORMAL) even after recovery
    # Both steps have buffer crossing zero but buffer_max > 0
    _, r0 = evaluate_replay_step(ReplayScenarioId.CONNECTING_RECOVERY, 0, base_now)
    _, r1 = evaluate_replay_step(ReplayScenarioId.CONNECTING_RECOVERY, 1, base_now)
    assert r0.risk_level == RiskLevel.CAUTION  # Tight buffer
    assert r1.risk_level == RiskLevel.CAUTION  # REPLAY mode prevents NORMAL
    assert r1.buffer_seconds > r0.buffer_seconds  # Verify buffer improvement

    # 5. Infeasible Plan B
    step_b, b0 = evaluate_replay_step(ReplayScenarioId.INFEASIBLE_PLAN_B, 0, base_now)
    assert step_b.plan_b_recommended
    assert b0.risk_level == RiskLevel.LIKELY_INFEASIBLE
