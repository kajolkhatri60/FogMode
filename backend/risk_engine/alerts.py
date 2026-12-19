from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from backend.models.assessment import RiskAssessment


@dataclass(frozen=True)
class AlertDecision:
    send: bool
    state: str
    reason: str
    alert_key: str | None


def evaluate_alert(
    assessment: RiskAssessment,
    *,
    previous_state: str | None = None,
    latest_safe_decision: datetime | None = None,
    now: datetime | None = None,
    last_alert_at: datetime | None = None,
    cooldown_minutes: int = 15,
    platform_changed: bool = False,
) -> AlertDecision:
    state = (
        assessment.risk_level.value
        if hasattr(assessment.risk_level, "value")
        else assessment.risk_level
    )
    if state == "UNKNOWN":
        return AlertDecision(
            False, state, "Evidence is insufficient for a risk alert.", None
        )
    if previous_state == state and not platform_changed:
        deadline_due = bool(
            latest_safe_decision and now and now >= latest_safe_decision
        )
        if not deadline_due:
            return AlertDecision(
                False, state, "No material state change; duplicate suppressed.", None
            )
        if (
            last_alert_at
            and now
            and (now - last_alert_at).total_seconds() < cooldown_minutes * 60
        ):
            return AlertDecision(
                False, state, "Repeated deadline alert suppressed by cooldown.", None
            )
    reason = (
        "Platform changed; reassess the transfer."
        if platform_changed
        else f"Connection state changed to {state}."
    )
    if latest_safe_decision and now and now >= latest_safe_decision:
        reason = "The latest safe decision time has arrived."
    key = f"{state}:{int(latest_safe_decision.timestamp()) if latest_safe_decision else 'none'}:{'platform' if platform_changed else 'risk'}"
    return AlertDecision(True, state, reason, key)
