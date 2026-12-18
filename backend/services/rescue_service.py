"""Plan B connection and rescue option recommendations with explicit caveats."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from backend.models.assessment import RiskLevel
from backend.models.dashboard import JourneyResponse


@dataclass(frozen=True)
class RescueRecommendation:
    """Structured rescue/Plan B action surfaced to passengers and UI."""

    option_id: str
    title: str
    kind: Literal["ALTERNATE_TRAIN", "TRANSFER_ADJUSTMENT", "ASSISTANCE"]
    feasible: bool
    buffer_seconds: int | None
    departure_station: str
    arrival_station: str
    departure_at: datetime | None
    arrival_at: datetime | None
    summary: str
    caveat: str


@dataclass(frozen=True)
class RescuePlanResult:
    """Complete Plan B response for a journey."""

    journey_id: str
    risk_level: RiskLevel
    recommended: bool
    ticket_availability_verified: bool
    disclaimer: str
    options: list[RescueRecommendation]


def build_rescue_plan(
    journey: JourneyResponse,
    *,
    now: datetime,
    alternate_trains: list[tuple[str, str, str, datetime, datetime, int]] | None = None,
) -> RescuePlanResult:
    """Build conservative Plan B / rescue recommendations for a journey."""
    risk = journey.assessment.risk_level
    recommended = risk in {RiskLevel.HIGH_RISK, RiskLevel.LIKELY_INFEASIBLE}
    inbound_leg, outbound_leg = journey.legs
    station = journey.connection_station
    buffer_sec = journey.assessment.buffer_seconds

    options: list[RescueRecommendation] = []

    # 1. Station assistance / transfer adjustment option when profile has constraints
    profile = journey.passenger_profile
    needs_assistance = (
        profile.avoid_stairs
        or str(profile.mobility).upper().endswith("WHEELCHAIR")
        or str(profile.luggage).upper().endswith("HEAVY")
    )
    if needs_assistance:
        feasible = buffer_sec is not None and buffer_sec >= 0
        options.append(
            RescueRecommendation(
                option_id="rescue_assistance",
                title="Request station porter / accessible transfer assistance",
                kind="ASSISTANCE",
                feasible=feasible,
                buffer_seconds=buffer_sec,
                departure_station=station,
                arrival_station=station,
                departure_at=now,
                arrival_at=outbound_leg.scheduled_departure,
                summary=(
                    "Prioritize step-free / lift-assisted routing at "
                    f"{station} to reduce platform-transfer variance."
                ),
                caveat="Assistance availability is subject to on-ground station staffing.",
            )
        )

    # 2. Hold / verify latest safe decision window for outbound leg
    outbound_buffer = (
        int((outbound_leg.scheduled_departure - now).total_seconds())
        if outbound_leg.scheduled_departure > now
        else 0
    )
    options.append(
        RescueRecommendation(
            option_id="rescue_verify_outbound",
            title=f"Verify live status of {outbound_leg.train_number}",
            kind="TRANSFER_ADJUSTMENT",
            feasible=outbound_buffer > 300,
            buffer_seconds=buffer_sec,
            departure_station=station,
            arrival_station=outbound_leg.to_station,
            departure_at=outbound_leg.scheduled_departure,
            arrival_at=outbound_leg.scheduled_arrival,
            summary=(
                f"Confirm whether {outbound_leg.train_number} is holding at "
                f"{station} before committing to a missed-connection claim."
            ),
            caveat="Live holding decisions are not guaranteed by schedule snapshots.",
        )
    )

    # 3. Alternate trains (either caller-supplied or deterministic fallback)
    supplied = alternate_trains or [
        (
            f"ALT-{outbound_leg.train_number}",
            station,
            outbound_leg.to_station,
            outbound_leg.scheduled_departure + timedelta(hours=1),
            outbound_leg.scheduled_arrival + timedelta(hours=1),
            1800,
        )
    ]
    for idx, (train_no, orig, dest, dep_at, arr_at, alt_buffer_sec) in enumerate(supplied):
        options.append(
            RescueRecommendation(
                option_id=f"rescue_alt_{idx}",
                title=f"Board next service {train_no} ({orig} -> {dest})",
                kind="ALTERNATE_TRAIN",
                feasible=arr_at > inbound_leg.scheduled_arrival,
                buffer_seconds=alt_buffer_sec,
                departure_station=orig,
                arrival_station=dest,
                departure_at=dep_at,
                arrival_at=arr_at,
                summary=(
                    f"Fallback connection via {train_no} departing {orig} "
                    f"at {dep_at.isoformat()}."
                ),
                caveat=(
                    "Ticket availability, fare rules, and seat/berth validity "
                    "are not verified by FogMode."
                ),
            )
        )

    options.sort(
        key=lambda o: (
            not o.feasible,
            -(o.buffer_seconds if o.buffer_seconds is not None else -10**9),
            o.option_id,
        )
    )

    return RescuePlanResult(
        journey_id=journey.journey_id,
        risk_level=risk,
        recommended=recommended,
        ticket_availability_verified=False,
        disclaimer=(
            "Plan B options are informational only; ticket validity and "
            "seat availability are not verified."
        ),
        options=options,
    )
