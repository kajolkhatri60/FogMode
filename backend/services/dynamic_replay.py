"""Deterministic dynamic replay scenarios using the shared decision bridge."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from backend.models.assessment import RiskAssessment, RiskLevel, RiskReason
from backend.models.journey import DataMode
from backend.models.passenger import (
    Luggage,
    Mobility,
    PassengerProfile,
    StationFamiliarity,
)
from backend.models.railway import DataProvenance, TrainSnapshot, TrainStatus
from backend.services.decision_bridge import build_risk_assessment
from backend.services.railway_refresh import EvidenceMode, RailwayEvidence

# Illustrative simulation inputs, not calibrated live prediction errors.
REPLAY_TIMING_UNCERTAINTY_SECONDS = 60
REPLAY_BASE_TIME = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)


class ReplayScenarioId(StrEnum):
    DELAY_ESCALATION = "DELAY_ESCALATION"
    PLATFORM_CHANGE = "PLATFORM_CHANGE"
    STALE_UNCERTAINTY = "STALE_UNCERTAINTY"
    CONNECTING_RECOVERY = "CONNECTING_RECOVERY"
    INFEASIBLE_PLAN_B = "INFEASIBLE_PLAN_B"


@dataclass(frozen=True)
class ReplayStep:
    step_index: int
    label: str
    offset_minutes: int
    ev_in: RailwayEvidence
    ev_out: RailwayEvidence
    platform_changed: bool = False
    plan_b_recommended: bool = False


def _snap(
    *,
    train_number: str,
    origin_date: date,
    station: str,
    seq: int,
    arrival: datetime,
    departure: datetime,
    platform: str,
    updated_at: datetime,
    fetched_at: datetime,
    scheduled_arrival: datetime | None = None,
    scheduled_departure: datetime | None = None,
) -> TrainSnapshot:
    """Create a replay snapshot with PREDICTED timing (no actual values for future events)."""
    return TrainSnapshot(
        train_number=train_number,
        origin_start_date=origin_date,
        station_code=station,
        stop_sequence=seq,
        status=TrainStatus.RUNNING,
        scheduled_arrival=scheduled_arrival or arrival,
        scheduled_departure=scheduled_departure or departure,
        expected_arrival=arrival,
        expected_departure=departure,
        actual_arrival=None,  # Not yet occurred
        actual_departure=None,  # Not yet occurred
        timing_provenance=DataProvenance.PREDICTED,
        platform=platform,
        platform_provenance=DataProvenance.PREDICTED,
        source="REPLAY_DYNAMIC",
        source_updated_at=updated_at,
        fetched_at=fetched_at,
    )


def build_replay_steps(
    scenario: ReplayScenarioId,
    base_now: datetime,
    *,
    station: str = "KYN",
    in_train: str = "12919",
    out_train: str = "12101",
) -> list[ReplayStep]:
    """Return sequenced replay observations for a deterministic scenario."""
    origin_in = base_now.date()
    origin_out = (base_now + timedelta(hours=1)).date()

    if scenario == ReplayScenarioId.DELAY_ESCALATION:
        t0 = base_now
        t1 = base_now + timedelta(minutes=10)
        return [
            ReplayStep(
                0,
                "Initial positive buffer",
                0,
                RailwayEvidence(
                    _snap(
                        train_number=in_train,
                        origin_date=origin_in,
                        station=station,
                        seq=10,
                        arrival=t0 + timedelta(minutes=15),
                        departure=t0 + timedelta(minutes=17),
                        platform="2",
                        updated_at=t0,
                        fetched_at=t0,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_0",
                ),
                RailwayEvidence(
                    _snap(
                        train_number=out_train,
                        origin_date=origin_out,
                        station=station,
                        seq=4,
                        arrival=t0 + timedelta(minutes=55),
                        departure=t0 + timedelta(minutes=60),
                        platform="4",
                        updated_at=t0,
                        fetched_at=t0,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_0",
                ),
            ),
            ReplayStep(
                1,
                "Incoming delay erodes buffer",
                10,
                RailwayEvidence(
                    _snap(
                        train_number=in_train,
                        origin_date=origin_in,
                        station=station,
                        seq=10,
                        arrival=t0 + timedelta(minutes=57),
                        departure=t0 + timedelta(minutes=59),
                        scheduled_arrival=t0 + timedelta(minutes=15),
                        scheduled_departure=t0 + timedelta(minutes=17),
                        platform="2",
                        updated_at=t1,
                        fetched_at=t1,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_1",
                ),
                RailwayEvidence(
                    _snap(
                        train_number=out_train,
                        origin_date=origin_out,
                        station=station,
                        seq=4,
                        arrival=t0 + timedelta(minutes=55),
                        departure=t0 + timedelta(minutes=60),
                        platform="4",
                        updated_at=t1,
                        fetched_at=t1,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_1",
                ),
            ),
        ]

    if scenario == ReplayScenarioId.PLATFORM_CHANGE:
        t0 = base_now
        t1 = base_now + timedelta(minutes=5)
        return [
            ReplayStep(
                0,
                "Same-platform transfer",
                0,
                RailwayEvidence(
                    _snap(
                        train_number=in_train,
                        origin_date=origin_in,
                        station=station,
                        seq=10,
                        arrival=t0 + timedelta(minutes=20),
                        departure=t0 + timedelta(minutes=22),
                        platform="3",
                        updated_at=t0,
                        fetched_at=t0,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_0",
                ),
                RailwayEvidence(
                    _snap(
                        train_number=out_train,
                        origin_date=origin_out,
                        station=station,
                        seq=4,
                        arrival=t0 + timedelta(minutes=25),
                        departure=t0 + timedelta(minutes=30),
                        platform="3",
                        updated_at=t0,
                        fetched_at=t0,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_0",
                ),
            ),
            ReplayStep(
                1,
                "Cross-platform shift raises risk",
                5,
                RailwayEvidence(
                    _snap(
                        train_number=in_train,
                        origin_date=origin_in,
                        station=station,
                        seq=10,
                        arrival=t0 + timedelta(minutes=20),
                        departure=t0 + timedelta(minutes=22),
                        platform="3",
                        updated_at=t1,
                        fetched_at=t1,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_1",
                ),
                RailwayEvidence(
                    _snap(
                        train_number=out_train,
                        origin_date=origin_out,
                        station=station,
                        seq=4,
                        arrival=t0 + timedelta(minutes=25),
                        departure=t0 + timedelta(minutes=30),
                        platform="7",
                        updated_at=t1,
                        fetched_at=t1,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_1",
                ),
                platform_changed=True,
            ),
        ]

    if scenario == ReplayScenarioId.STALE_UNCERTAINTY:
        stale_at = base_now - timedelta(minutes=45)
        return [
            ReplayStep(
                0,
                "Stale cached inbound & missing outbound",
                0,
                RailwayEvidence(
                    _snap(
                        train_number=in_train,
                        origin_date=origin_in,
                        station=station,
                        seq=10,
                        arrival=base_now + timedelta(minutes=20),
                        departure=base_now + timedelta(minutes=22),
                        platform="2",
                        updated_at=stale_at,
                        fetched_at=stale_at,
                    ),
                    EvidenceMode.CACHED,
                    "STALE_CACHE",
                ),
                RailwayEvidence(None, EvidenceMode.UNAVAILABLE, "QUOTA_DEFERRED"),
            )
        ]

    if scenario == ReplayScenarioId.CONNECTING_RECOVERY:
        t0 = base_now
        t1 = base_now + timedelta(minutes=8)
        return [
            ReplayStep(
                0,
                "Tight connection before recovery",
                0,
                RailwayEvidence(
                    _snap(
                        train_number=in_train,
                        origin_date=origin_in,
                        station=station,
                        seq=10,
                        arrival=t0 + timedelta(minutes=20),
                        departure=t0 + timedelta(minutes=22),
                        platform="2",
                        updated_at=t0,
                        fetched_at=t0,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_0",
                ),
                RailwayEvidence(
                    _snap(
                        train_number=out_train,
                        origin_date=origin_out,
                        station=station,
                        seq=4,
                        arrival=t0 + timedelta(minutes=22),
                        departure=t0 + timedelta(minutes=24),
                        platform="4",
                        updated_at=t0,
                        fetched_at=t0,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_0",
                ),
            ),
            ReplayStep(
                1,
                "Connecting train delayed, restoring buffer",
                8,
                RailwayEvidence(
                    _snap(
                        train_number=in_train,
                        origin_date=origin_in,
                        station=station,
                        seq=10,
                        arrival=t0 + timedelta(minutes=20),
                        departure=t0 + timedelta(minutes=22),
                        platform="2",
                        updated_at=t1,
                        fetched_at=t1,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_1",
                ),
                RailwayEvidence(
                    _snap(
                        train_number=out_train,
                        origin_date=origin_out,
                        station=station,
                        seq=4,
                        arrival=t1 + timedelta(minutes=65),
                        departure=t1 + timedelta(minutes=70),
                        scheduled_arrival=t0 + timedelta(minutes=22),
                        scheduled_departure=t0 + timedelta(minutes=24),
                        platform="4",
                        updated_at=t1,
                        fetched_at=t1,
                    ),
                    EvidenceMode.LIVE,
                    "REPLAY_STEP_1",
                ),
            ),
        ]

    # INFEASIBLE_PLAN_B
    return [
        ReplayStep(
            0,
            "Inbound arrives after connecting departure",
            0,
            RailwayEvidence(
                _snap(
                    train_number=in_train,
                    origin_date=origin_in,
                    station=station,
                    seq=10,
                    arrival=base_now + timedelta(minutes=45),
                    departure=base_now + timedelta(minutes=47),
                    platform="2",
                    updated_at=base_now,
                    fetched_at=base_now,
                ),
                EvidenceMode.LIVE,
                "REPLAY_INFEASIBLE",
            ),
            RailwayEvidence(
                _snap(
                    train_number=out_train,
                    origin_date=origin_out,
                    station=station,
                    seq=4,
                    arrival=base_now + timedelta(minutes=20),
                    departure=base_now + timedelta(minutes=25),
                    platform="4",
                    updated_at=base_now,
                    fetched_at=base_now,
                ),
                EvidenceMode.LIVE,
                "REPLAY_INFEASIBLE",
            ),
            plan_b_recommended=True,
        )
    ]


def evaluate_replay_step(
    scenario: ReplayScenarioId,
    step_index: int,
    base_now: datetime,
    passenger_profile: PassengerProfile | None = None,
) -> tuple[ReplayStep, RiskAssessment]:
    """Evaluate a replay scenario step with the shared decision bridge."""
    steps = build_replay_steps(scenario, base_now)
    clamped = max(0, min(step_index, len(steps) - 1))
    step = steps[clamped]
    now = base_now + timedelta(minutes=step.offset_minutes)
    profile = passenger_profile or PassengerProfile(
        mobility=Mobility.STANDARD,
        luggage=Luggage.LIGHT,
        station_familiarity=StationFamiliarity.FAMILIAR,
        party_size=1,
        avoid_stairs=False,
    )
    route_minutes = 10.0

    if scenario == ReplayScenarioId.PLATFORM_CHANGE:
        route_minutes = 18.0 if step.platform_changed else 4.0

    # Timing bounds are illustrative simulation inputs only.
    assessment = build_risk_assessment(
        now=now,
        data_mode=DataMode.REPLAY,
        passenger_profile=profile,
        evidences=(step.ev_in, step.ev_out),
        route_minutes=route_minutes,
        arrival_uncertainty_seconds=REPLAY_TIMING_UNCERTAINTY_SECONDS,
        departure_uncertainty_seconds=REPLAY_TIMING_UNCERTAINTY_SECONDS,
    )

    assessment.reasons.append(
        RiskReason(
            code="REPLAY_ASSUMPTIONS",
            message=(
                "Illustrative timing bounds and route durations "
                "are used for this simulation, not a live prediction."
            ),
        )
    )

    if step.platform_changed:
        assessment.reasons.append(
            RiskReason(
                code="PLATFORM_CHANGED",
                message="The connecting platform changed in this simulation.",
            )
        )

    return replace(
        step,
        plan_b_recommended=assessment.risk_level in (
            RiskLevel.HIGH_RISK,
            RiskLevel.LIKELY_INFEASIBLE,
        ),
    ), assessment


def scenario_expected_risk_levels() -> dict[ReplayScenarioId, list[RiskLevel]]:
    return {
        ReplayScenarioId.DELAY_ESCALATION: [RiskLevel.CAUTION, RiskLevel.HIGH_RISK],
        ReplayScenarioId.PLATFORM_CHANGE: [RiskLevel.CAUTION, RiskLevel.HIGH_RISK],
        ReplayScenarioId.STALE_UNCERTAINTY: [RiskLevel.UNKNOWN],
        ReplayScenarioId.CONNECTING_RECOVERY: [RiskLevel.HIGH_RISK, RiskLevel.CAUTION],
        ReplayScenarioId.INFEASIBLE_PLAN_B: [RiskLevel.LIKELY_INFEASIBLE],
    }
