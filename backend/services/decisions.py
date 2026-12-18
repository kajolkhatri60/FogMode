"""Transfer estimates, action deadlines, and conservative API-shaped rescue ranking."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from backend.models.dashboard import ResolvedJourneyLeg
from backend.models.decision import TimeRange
from backend.models.passenger import (
    Luggage,
    Mobility,
    PassengerProfile,
    StationFamiliarity,
)
from backend.models.rescue import (
    Availability,
    Feasibility,
    RescueKind,
    RescueOptionResult,
    RescueResponse,
)


def last_safe_decision(
    departure_earliest: datetime, transfer: TimeRange | None
) -> datetime | None:
    """Latest conservative inbound arrival; unknown transfer yields no invented deadline."""
    if departure_earliest.tzinfo is None or departure_earliest.utcoffset() is None:
        raise ValueError("departure time must be timezone-aware")
    if transfer is None:
        return None
    return departure_earliest - timedelta(minutes=transfer.high_minutes)


def estimate_transfer(
    *,
    route_minutes: float | None,
    profile: str = "standard",
    luggage: bool = False,
    unfamiliar: bool = False,
    boarding_margin: float = 3,
    alighting_minutes: float = 2,
    feedback_residual: float = 0,
    feedback_count: int = 0,
) -> TimeRange | None:
    """Estimate a range from known route time; missing route returns UNKNOWN (None)."""
    if route_minutes is None:
        return None
    if min(route_minutes, boarding_margin, alighting_minutes) < 0:
        raise ValueError("durations cannot be negative")
    factors = {
        "fast": 0.85,
        "standard": 1.0,
        "slow": 1.3,
        "mobility_aid": 1.6,
        "STANDARD": 1.0,
        "SLOW_WALKING": 1.3,
        "WHEELCHAIR": 1.6,
    }
    if profile not in factors:
        raise ValueError(f"unknown transfer profile: {profile}")
    adjustment = feedback_residual * min(max(feedback_count, 0) / 20, 1)
    center = (
        route_minutes * factors[profile]
        + boarding_margin
        + alighting_minutes
        + (3 if luggage else 0)
        + (3 if unfamiliar else 0)
        + adjustment
    )
    spread = max(2, center * 0.2)
    return TimeRange(max(0, center - spread), center + spread)


def estimate_for_passenger(
    route_minutes: float | None,
    passenger: PassengerProfile,
    *,
    route_accessible: bool | None = None,
    **kwargs,
) -> TimeRange | None:
    """Map API passenger preferences to the transparent transfer-time estimator."""
    mobility = getattr(passenger.mobility, "value", passenger.mobility)
    luggage = getattr(passenger.luggage, "value", passenger.luggage)
    familiarity = getattr(
        passenger.station_familiarity, "value", passenger.station_familiarity
    )
    avoid_stairs = bool(passenger.avoid_stairs) or mobility == Mobility.WHEELCHAIR.value
    if avoid_stairs and route_accessible is not True:
        return None
    return estimate_transfer(
        route_minutes=route_minutes,
        profile=mobility,
        luggage=luggage in (Luggage.LIGHT.value, Luggage.HEAVY.value),
        unfamiliar=familiarity
        in (StationFamiliarity.FIRST_VISIT.value, StationFamiliarity.UNKNOWN.value),
        **kwargs,
    )


@dataclass(frozen=True)
class RescueOption:
    name: str
    transfer: TimeRange | None
    kind: RescueKind = RescueKind.NAVIGATION
    availability: Availability = Availability.NOT_REQUIRED
    setup_deadline: datetime | None = None
    setup_lead_minutes: float = 0
    alternative_leg: ResolvedJourneyLeg | None = None


def rank_rescue_options(
    *,
    arrival: datetime,
    departure: datetime,
    options: list[RescueOption],
    now: datetime,
    journey_version: int,
    assessment_id: str,
    arrival_uncertainty_seconds: int | None = None,
    departure_uncertainty_seconds: int | None = None,
) -> RescueResponse:
    """Return API-contract rescue options; only evidence-backed positive buffers are recommended."""
    for label, value in (("arrival", arrival), ("departure", departure), ("now", now)):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{label} must be timezone-aware")
    for uncertainty in (arrival_uncertainty_seconds, departure_uncertainty_seconds):
        if uncertainty is not None and (
            type(uncertainty) is not int or uncertainty < 0
        ):
            raise ValueError("Timing uncertainty must be nonnegative integer seconds")
    timing_known = (
        arrival_uncertainty_seconds is not None
        and departure_uncertainty_seconds is not None
    )
    output: list[RescueOptionResult] = []
    for option in options:
        if option.setup_lead_minutes < 0:
            raise ValueError("setup lead time cannot be negative")
        option_departure = (
            option.alternative_leg.scheduled_departure
            if option.alternative_leg is not None
            else departure
        )
        available = int((option_departure - arrival).total_seconds())
        transfer_seconds = (
            round((option.transfer.low_minutes + option.transfer.high_minutes) * 30)
            if option.transfer
            else None
        )
        buffer_seconds = (
            available - transfer_seconds if transfer_seconds is not None else None
        )
        action_deadline = option.setup_deadline
        setup_known = option.setup_lead_minutes == 0 or action_deadline is not None
        timely = setup_known and (
            action_deadline is None
            or now + timedelta(minutes=option.setup_lead_minutes) <= action_deadline
        )
        availability = option.availability
        if (
            option.kind == RescueKind.PORTER
            and availability == Availability.NOT_REQUIRED
        ):
            availability = Availability.UNKNOWN
        if availability == Availability.UNAVAILABLE:
            feasibility, reason = (
                Feasibility.UNAVAILABLE,
                "This assistance or intervention is unavailable.",
            )
        elif (
            option.kind == RescueKind.ALTERNATIVE_SERVICE
            and option.alternative_leg is None
        ):
            feasibility, reason = (
                Feasibility.UNCERTAIN,
                "No dated alternative service was supplied.",
            )
        elif option_departure <= now:
            feasibility, reason = (
                Feasibility.INFEASIBLE,
                "The usable departure window has passed.",
            )
        elif option.kind == RescueKind.ALTERNATIVE_SERVICE:
            feasibility, reason = (
                Feasibility.UNCERTAIN,
                "Alternative service timing and ticket availability require verification.",
            )
        elif option.transfer is None:
            feasibility, reason = (
                Feasibility.UNCERTAIN,
                "Transfer duration is unknown; feasibility cannot be confirmed.",
            )
        elif not timely:
            feasibility, reason = (
                (
                    Feasibility.INFEASIBLE,
                    "There is not enough time to arrange this option.",
                )
                if setup_known
                else (Feasibility.UNCERTAIN, "The setup deadline is unknown.")
            )
        elif availability == Availability.UNKNOWN:
            feasibility, reason = (
                Feasibility.UNCERTAIN,
                "Availability is not confirmed.",
            )
        elif not timing_known:
            feasibility, reason = (
                Feasibility.UNCERTAIN,
                "Timing uncertainty is unavailable; feasibility cannot be confirmed safe.",
            )
        else:
            low = (
                available
                - (arrival_uncertainty_seconds or 0)
                - (departure_uncertainty_seconds or 0)
                - round(option.transfer.high_minutes * 60)
            )
            high = (
                available
                + (arrival_uncertainty_seconds or 0)
                + (departure_uncertainty_seconds or 0)
                - round(option.transfer.low_minutes * 60)
            )
            if high < 0:
                feasibility, reason = (
                    Feasibility.INFEASIBLE,
                    "Even the optimistic transfer bound exceeds the available time.",
                )
            elif low <= 0:
                feasibility, reason = (
                    Feasibility.UNCERTAIN,
                    "The conservative buffer reaches or crosses zero.",
                )
            else:
                feasibility, reason = (
                    Feasibility.FEASIBLE,
                    "Confirmed availability and conservative buffer are sufficient.",
                )
        output.append(
            RescueOptionResult(
                option_id=option.name,
                kind=option.kind,
                feasibility=feasibility,
                transfer_seconds=transfer_seconds,
                buffer_seconds=buffer_seconds,
                action_deadline=action_deadline,
                reason=reason,
                alternative_leg=option.alternative_leg,
                availability=availability,
            )
        )
    output.sort(
        key=lambda item: (
            item.feasibility != Feasibility.FEASIBLE,
            -(item.buffer_seconds if item.buffer_seconds is not None else -(10**12)),
            item.option_id,
        )
    )
    recommendation = next(
        (item.option_id for item in output if item.feasibility == Feasibility.FEASIBLE),
        None,
    )
    return RescueResponse(
        journey_version=journey_version,
        assessment_id=assessment_id,
        options=output,
        recommended_option_id=recommendation,
    )
