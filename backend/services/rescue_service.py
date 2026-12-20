"""Plan B connection and rescue option recommendations with explicit caveats."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Literal

from backend.models.assessment import RiskLevel
from backend.models.dashboard import JourneyResponse
from backend.models.journey import DataMode
from backend.services.timetable_service import alternative_services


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
    train_number: str | None = None
    selectable: bool = False


@dataclass(frozen=True)
class RescuePlanResult:
    """Complete Plan B response for a journey."""

    journey_id: str
    risk_level: RiskLevel
    recommended: bool
    ticket_availability_verified: bool
    disclaimer: str
    options: list[RescueRecommendation]
    journey_version: int
    data_mode: DataMode


def timetable_tracking(journey: JourneyResponse) -> bool:
    return journey.data_mode == DataMode.CACHED and all(
        leg.interchange_snapshot is not None
        and leg.interchange_snapshot.source == "TIMETABLE"
        for leg in journey.legs
    )


def alternative_option_id(
    journey: JourneyResponse,
    train_number: str,
    origin: str,
    destination: str,
    departure: datetime,
    arrival: datetime,
) -> str:
    """Bind an alternative to its dated service and journey version."""
    material = "|".join(
        (
            journey.journey_id,
            str(journey.version),
            train_number,
            origin,
            destination,
            departure.isoformat(),
            arrival.isoformat(),
        )
    )
    return "rescue_alt_" + sha256(material.encode()).hexdigest()[:32]


def build_rescue_plan(
    journey: JourneyResponse,
    *,
    now: datetime,
    alternate_trains: list[tuple[str, str, str, datetime, datetime, int]] | None = None,
) -> RescuePlanResult:
    """Build conservative Plan B / rescue recommendations for a journey."""
    risk = journey.assessment.risk_level
    recommended = risk in {RiskLevel.HIGH_RISK, RiskLevel.LIKELY_INFEASIBLE}
    _inbound_leg, outbound_leg = journey.legs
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
        feasible = False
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
    options.append(
        RescueRecommendation(
            option_id="rescue_verify_outbound",
            title=f"Verify live status of {outbound_leg.train_number}",
            kind="TRANSFER_ADJUSTMENT",
            feasible=False,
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

    # Use the scenario clock for synthetic journeys.
    evaluation_now = (
        journey.assessment.evaluated_at if journey.data_mode == DataMode.REPLAY else now
    )

    arrival = journey.assessment.inbound_arrival
    transfer = journey.assessment.transfer.max_seconds

    ready = None

    if arrival is not None and transfer is not None and risk != RiskLevel.UNKNOWN:
        ready = max(
            evaluation_now,
            arrival + timedelta(seconds=transfer),
        )

    supplied = alternate_trains

    if supplied is None:
        supplied = [
            (
                leg.train_number,
                leg.from_station,
                leg.to_station,
                leg.scheduled_departure,
                leg.scheduled_arrival,
                0,
            )
            for leg in alternative_services(
                journey,
                ready or evaluation_now,
            )
        ]

    supplied = sorted(supplied, key=lambda item: item[3])

    for train_no, orig, dest, dep_at, arr_at, _ in supplied:
        if (
            orig != station
            or dest != outbound_leg.to_station
            or dep_at < evaluation_now
            or arr_at <= dep_at
        ):
            continue

        alt_buffer_sec = (
            int((dep_at - ready).total_seconds()) if ready is not None else None
        )

        if alt_buffer_sec is not None and alt_buffer_sec < 0:
            continue

        replay = journey.data_mode == DataMode.REPLAY

        options.append(
            RescueRecommendation(
                option_id=alternative_option_id(
                    journey, train_no, orig, dest, dep_at, arr_at
                ),
                train_number=train_no,
                title=(
                    f"Demo service {train_no}"
                    if replay
                    else f"Scheduled alternative {train_no}"
                ),
                kind="ALTERNATE_TRAIN",
                feasible=(replay and alt_buffer_sec is not None and alt_buffer_sec > 0),
                selectable=(
                    journey.status.value == "ACTIVE"
                    and (
                        (replay and alt_buffer_sec is not None and alt_buffer_sec > 0)
                        or (
                            timetable_tracking(journey)
                            and now
                            < dep_at
                            <= min(
                                now + timedelta(days=7),
                                journey.created_at + timedelta(days=7),
                            )
                            and dep_at > journey.legs[0].scheduled_arrival
                            and (alt_buffer_sec is None or alt_buffer_sec > 0)
                        )
                    )
                ),
                buffer_seconds=alt_buffer_sec,
                departure_station=orig,
                arrival_station=dest,
                departure_at=dep_at,
                arrival_at=arr_at,
                summary=(f"Alternative connection via {train_no}."),
                caveat=(
                    "Synthetic demonstration service. "
                    "Ticket availability is not verified."
                    if replay
                    else "Live operation, delay and ticket availability "
                    "are not verified."
                ),
            )
        )

    options.sort(
        key=lambda option: (
            not option.selectable,
            option.kind != "ALTERNATE_TRAIN",
            option.arrival_at or evaluation_now,
            option.departure_at or evaluation_now,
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
        journey_version=journey.version,
        data_mode=journey.data_mode,
    )
