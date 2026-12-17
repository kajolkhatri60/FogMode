from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from backend.models.decision import TimeRange


def last_safe_decision(departure_earliest: datetime, transfer: TimeRange) -> datetime:
    """Latest conservative inbound arrival, using the earliest possible departure."""
    return departure_earliest - timedelta(minutes=transfer.high_minutes)


def estimate_transfer(*, route_minutes: float | None, profile: str = "standard", luggage: bool = False,
                      unfamiliar: bool = False, boarding_margin: float = 3,
                      alighting_minutes: float = 2, feedback_residual: float = 0,
                      feedback_count: int = 0) -> TimeRange:
    """Transparent transfer estimate; profile factors are provisional policy defaults."""
    if route_minutes is None:
        return TimeRange(10, 25)
    if min(route_minutes, boarding_margin, alighting_minutes) < 0:
        raise ValueError("durations cannot be negative")
    factors = {"fast": .85, "standard": 1.0, "slow": 1.3, "mobility_aid": 1.6}
    if profile not in factors:
        raise ValueError(f"unknown transfer profile: {profile}")
    adjustment = feedback_residual * min(max(feedback_count, 0) / 20, 1)
    center = (route_minutes * factors[profile] + boarding_margin + alighting_minutes + (3 if luggage else 0) + (3 if unfamiliar else 0) + adjustment)
    spread = max(2, center * .2)
    return TimeRange(max(0, center - spread), center + spread)


@dataclass(frozen=True)
class RescueOption:
    name: str
    transfer: TimeRange
    available: bool = True
    setup_deadline: datetime | None = None
    setup_lead_minutes: float = 0
    arrival_at_destination: datetime | None = None


def rank_rescue_options(*, arrival: datetime, departure: datetime,
                        options: list[RescueOption], now: datetime | None = None) -> list[dict]:
    """Enumerate safe interventions and rank feasible options ahead of unsafe ones."""
    result = []
    for option in options:
        available_minutes = (departure - arrival).total_seconds() / 60
        buffer_low = available_minutes - option.transfer.high_minutes
        deadline = option.setup_deadline
        timely = deadline is None or now is None or now + timedelta(minutes=option.setup_lead_minutes) <= deadline
        feasible = option.available and timely and buffer_low > 0
        result.append({"name": option.name, "feasible": feasible, "buffer_low_minutes": buffer_low,
                       "reason": "Conservative buffer is positive." if feasible else "Unavailable, late to arrange, or conservative buffer is not positive."})
    return sorted(result, key=lambda x: (not x["feasible"], -x["buffer_low_minutes"], x["name"]))

