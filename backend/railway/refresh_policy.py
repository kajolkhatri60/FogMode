"""Adaptive, budget-aware refresh scheduling policy."""

from dataclasses import dataclass
from enum import StrEnum


class RefreshReason(StrEnum):
    CACHE_MISS = "CACHE_MISS"
    INTERVAL_ELAPSED = "INTERVAL_ELAPSED"
    CADENCE_WAIT = "CADENCE_WAIT"
    SHARED_COOLDOWN = "SHARED_COOLDOWN"


@dataclass(frozen=True)
class RefreshDecision:
    due: bool
    next_refresh_epoch: int
    interval_seconds: int
    reason: RefreshReason


@dataclass(frozen=True)
class RefreshPolicy:
    """Decide when another provider observation is worthwhile."""

    critical_interval: int = 120
    near_interval: int = 300
    approaching_interval: int = 900
    distant_interval: int = 1800

    critical_window: int = 1200
    near_window: int = 3600
    approaching_window: int = 10800

    def __post_init__(self) -> None:
        if not (
            0
            < self.critical_interval
            <= self.near_interval
            <= self.approaching_interval
            <= self.distant_interval
        ):
            raise ValueError("Invalid refresh intervals.")

        if not (
            0
            < self.critical_window
            < self.near_window
            < self.approaching_window
        ):
            raise ValueError("Invalid interchange time windows.")

    def select_interval(
        self,
        seconds_until_interchange: int | None,
        at_risk: bool,
    ) -> int:
        if seconds_until_interchange is None:
            return self.near_interval

        if (
            seconds_until_interchange <= self.critical_window
            and at_risk
        ):
            return self.critical_interval

        if seconds_until_interchange <= self.near_window:
            return self.near_interval

        if seconds_until_interchange <= self.approaching_window:
            return self.approaching_interval

        return self.distant_interval

    def decide(
        self,
        *,
        now_epoch: int,
        interchange_epoch: int | None,
        last_success_epoch: int | None,
        blocked_until_epoch: int,
        at_risk: bool,
    ) -> RefreshDecision:
        """Combine passenger urgency with shared provider cooldown."""

        seconds_remaining = (
            interchange_epoch - now_epoch
            if interchange_epoch is not None
            else None
        )

        interval = self.select_interval(
            seconds_remaining,
            at_risk,
        )

        if last_success_epoch is None:
            desired_refresh = now_epoch
            due_reason = RefreshReason.CACHE_MISS
        else:
            desired_refresh = last_success_epoch + interval
            due_reason = RefreshReason.INTERVAL_ELAPSED

        next_refresh = max(
            desired_refresh,
            blocked_until_epoch,
        )

        if next_refresh <= now_epoch:
            return RefreshDecision(
                due=True,
                next_refresh_epoch=now_epoch,
                interval_seconds=interval,
                reason=due_reason,
            )

        reason = (
            RefreshReason.SHARED_COOLDOWN
            if blocked_until_epoch >= desired_refresh
            else RefreshReason.CADENCE_WAIT
        )

        return RefreshDecision(
            due=False,
            next_refresh_epoch=next_refresh,
            interval_seconds=interval,
            reason=reason,
        )
