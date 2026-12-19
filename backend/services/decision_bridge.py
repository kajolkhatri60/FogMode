"""Adapter boundary between normalized railway evidence and Pydantic RiskAssessment."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from backend.models.assessment import (
    AssessmentMethod,
    EvidenceQuality,
    RecommendedAction,
    RiskAssessment,
    RiskLevel,
    TransferBasis,
    TransferEstimate,
)
from backend.models.decision import TimeRange
from backend.models.journey import DataMode
from backend.models.passenger import (
    Luggage,
    Mobility,
    PassengerProfile,
    StationFamiliarity,
)
from backend.risk_engine.assessment import assess_snapshots
from backend.services.railway_refresh import RailwayEvidence


def _profile_transfer_bounds(
    profile: PassengerProfile,
    *,
    route_minutes: float | None = None,
) -> tuple[int, int, int, TransferBasis]:
    """Return (min_seconds, estimate_seconds, max_seconds, basis) from profile."""
    base_minutes = route_minutes if route_minutes is not None else 12.0

    mobility_factor = {
        Mobility.STANDARD: 1.0,
        Mobility.SLOW_WALKING: 1.35,
        Mobility.WHEELCHAIR: 1.6,
    }[profile.mobility]

    luggage_add = {
        Luggage.NONE: 0.0,
        Luggage.LIGHT: 1.0,
        Luggage.HEAVY: 5.0,
    }[profile.luggage]

    familiarity_add = {
        StationFamiliarity.FAMILIAR: 0.0,
        StationFamiliarity.UNKNOWN: 2.0,
        StationFamiliarity.FIRST_VISIT: 4.0,
    }[profile.station_familiarity]

    stairs_add = 3.0 if profile.avoid_stairs else 0.0
    party_add = max(0, profile.party_size - 1) * 1.5

    est_minutes = base_minutes * mobility_factor + luggage_add + familiarity_add + stairs_add + party_add
    spread_minutes = max(3.0, est_minutes * 0.25)

    min_sec = max(0, round((est_minutes - spread_minutes) * 60))
    max_sec = max(min_sec, round((est_minutes + spread_minutes) * 60))
    est_sec = max(min_sec, min(max_sec, round(est_minutes * 60)))

    # Familiarity and mobility do not prove route or porter availability.
    basis = (
        TransferBasis.GUIDED
        if route_minutes is not None
        else TransferBasis.FALLBACK
    )

    return min_sec, est_sec, max_sec, basis


def build_risk_assessment(
    *,
    now: datetime,
    data_mode: DataMode,
    passenger_profile: PassengerProfile,
    evidences: tuple[RailwayEvidence, RailwayEvidence],
    route_minutes: float | None = None,
    route_accessible: bool | None = None,
    arrival_uncertainty_seconds: int | None = None,
    departure_uncertainty_seconds: int | None = None,
) -> RiskAssessment:
    """Compute a conservative Pydantic RiskAssessment from two-leg evidence.

    This adapter delegates to the authoritative assess_snapshots() engine while
    preserving compatibility with LIVE/CACHED/REPLAY evidence modes and profile-based
    transfer estimation.
    """
    ev_in, ev_out = evidences
    snap_in = ev_in.snapshot
    snap_out = ev_out.snapshot

    min_sec, est_sec, max_sec, basis = _profile_transfer_bounds(
        passenger_profile,
        route_minutes=route_minutes,
    )
    transfer = TimeRange(low_minutes=min_sec / 60, high_minutes=max_sec / 60)

    if passenger_profile.stairs_excluded and (
        route_minutes is None or route_accessible is not True
    ):
        transfer = None
        basis = TransferBasis.UNKNOWN

    # PRESERVE: Missing snapshot guard - engine requires non-None snapshots
    if snap_in is None or snap_out is None:
        reasons: list[dict[str, str]] = []
        for idx, ev in enumerate(evidences):
            reasons.append(
                {
                    "code": "LIVE_EVIDENCE_UNVERIFIED",
                    "message": (
                        f"Leg {idx + 1} resolved via {ev.mode.value.lower()} "
                        f"evidence ({ev.reason}); full transfer risk evaluation is pending."
                    ),
                }
            )
        return RiskAssessment(
            assessment_id=f"assess_{uuid4().hex[:12]}",
            evaluated_at=now,
            method=AssessmentMethod.INSUFFICIENT_DATA,
            risk_level=RiskLevel.UNKNOWN,
            miss_probability=None,
            evidence_quality=EvidenceQuality.INSUFFICIENT,
            inbound_arrival=None,
            outbound_departure=None,
            available_seconds=None,
            transfer=TransferEstimate(basis=TransferBasis.UNKNOWN),
            buffer_seconds=None,
            buffer_range_seconds=None,
            latest_feasible_arrival=None,
            conservative_latest_arrival=None,
            reasons=reasons,
            recommended_action=RecommendedAction.VERIFY_INFORMATION,
        )

    # Delegate to authoritative engine with explicit transfer estimate
    return assess_snapshots(
        inbound=snap_in,
        outbound=snap_out,
        transfer=transfer,
        now=now,
        data_mode=data_mode,
        arrival_uncertainty_seconds=arrival_uncertainty_seconds,
        departure_uncertainty_seconds=departure_uncertainty_seconds,
        transfer_basis=basis,
        transfer_estimate_seconds=est_sec if transfer is not None else None,
    )
