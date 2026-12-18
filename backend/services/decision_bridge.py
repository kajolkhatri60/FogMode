"""Adapter boundary between normalized railway evidence and Pydantic RiskAssessment."""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import uuid4

from backend.models.assessment import (
    AssessmentMethod,
    BufferRange,
    EvidenceQuality,
    RecommendedAction,
    RiskAssessment,
    RiskLevel,
    TransferBasis,
    TransferEstimate,
)
from backend.models.journey import DataMode
from backend.models.passenger import (
    Luggage,
    Mobility,
    PassengerProfile,
    StationFamiliarity,
)
from backend.models.railway import TrainSnapshot
from backend.services.railway_refresh import EvidenceMode, RailwayEvidence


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

    if profile.mobility == Mobility.WHEELCHAIR or profile.avoid_stairs:
        basis = TransferBasis.ASSISTED
    elif profile.station_familiarity == StationFamiliarity.FAMILIAR:
        basis = TransferBasis.GUIDED
    else:
        basis = TransferBasis.UNGUIDED

    return min_sec, est_sec, max_sec, basis


def _snapshot_arrival(snap: TrainSnapshot) -> datetime | None:
    return snap.actual_arrival or snap.expected_arrival or snap.scheduled_arrival


def _snapshot_departure(snap: TrainSnapshot) -> datetime | None:
    return snap.actual_departure or snap.expected_departure or snap.scheduled_departure


def _evidence_quality(
    evidences: tuple[RailwayEvidence, RailwayEvidence],
    now: datetime,
) -> EvidenceQuality:
    if any(ev.snapshot is None or ev.mode == EvidenceMode.UNAVAILABLE for ev in evidences):
        return EvidenceQuality.INSUFFICIENT

    if any(ev.mode == EvidenceMode.CACHED for ev in evidences):
        return EvidenceQuality.LIMITED

    for ev in evidences:
        snap = ev.snapshot
        if snap is not None and snap.source_updated_at is not None:
            age_seconds = (now - snap.source_updated_at).total_seconds()
            if age_seconds > 1800:
                return EvidenceQuality.LIMITED

    return EvidenceQuality.SUFFICIENT


def build_risk_assessment(
    *,
    now: datetime,
    data_mode: DataMode,
    passenger_profile: PassengerProfile,
    evidences: tuple[RailwayEvidence, RailwayEvidence],
    route_minutes: float | None = None,
) -> RiskAssessment:
    """Compute a conservative Pydantic RiskAssessment from two-leg evidence."""
    ev_in, ev_out = evidences
    snap_in = ev_in.snapshot
    snap_out = ev_out.snapshot

    min_sec, est_sec, max_sec, basis = _profile_transfer_bounds(
        passenger_profile,
        route_minutes=route_minutes,
    )
    transfer = TransferEstimate(
        estimate_seconds=est_sec,
        min_seconds=min_sec,
        max_seconds=max_sec,
        basis=basis,
    )

    quality = _evidence_quality(evidences, now)
    reasons: list[dict[str, str]] = []

    if snap_in is None or snap_out is None:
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

    arr_in = _snapshot_arrival(snap_in)
    dep_out = _snapshot_departure(snap_out)

    if arr_in is None or dep_out is None:
        reasons.append(
            {
                "code": "MISSING_INTERCHANGE_TIMING",
                "message": "Inbound arrival or outbound departure timing is missing.",
            }
        )
        return RiskAssessment(
            assessment_id=f"assess_{uuid4().hex[:12]}",
            evaluated_at=now,
            method=AssessmentMethod.INSUFFICIENT_DATA,
            risk_level=RiskLevel.UNKNOWN,
            miss_probability=None,
            evidence_quality=EvidenceQuality.INSUFFICIENT,
            inbound_arrival=arr_in,
            outbound_departure=dep_out,
            available_seconds=None,
            transfer=transfer,
            buffer_seconds=None,
            buffer_range_seconds=None,
            latest_feasible_arrival=None,
            conservative_latest_arrival=None,
            reasons=reasons,
            recommended_action=RecommendedAction.VERIFY_INFORMATION,
        )

    available_sec = int((dep_out - arr_in).total_seconds())
    buffer_sec = available_sec - est_sec
    buffer_min_sec = available_sec - max_sec
    buffer_max_sec = available_sec - min_sec

    latest_feasible = dep_out - timedelta(seconds=min_sec)
    conservative_latest = dep_out - timedelta(seconds=max_sec)

    if available_sec < 0 or buffer_max_sec < 0:
        risk_level = RiskLevel.LIKELY_INFEASIBLE
        action = RecommendedAction.CHECK_PLAN_B
        reasons.append(
            {
                "code": "CONNECTION_INFEASIBLE",
                "message": "Connecting departure does not leave a feasible transfer window.",
            }
        )
    elif buffer_min_sec < 0:
        risk_level = RiskLevel.HIGH_RISK
        action = RecommendedAction.REVIEW_RESCUE
        reasons.append(
            {
                "code": "BUFFER_RANGE_CROSSES_ZERO",
                "message": "Conservative transfer buffer is negative under uncertainty.",
            }
        )
    elif buffer_sec < 300 or quality == EvidenceQuality.LIMITED:
        risk_level = RiskLevel.CAUTION
        action = RecommendedAction.NAVIGATE if quality == EvidenceQuality.SUFFICIENT else RecommendedAction.VERIFY_INFORMATION
        reasons.append(
            {
                "code": "TIGHT_OR_CACHED_CONNECTION",
                "message": (
                    f"Connection uses {data_mode.value} evidence with {quality.value} quality."
                ),
            }
        )
    else:
        risk_level = RiskLevel.NORMAL
        action = RecommendedAction.PREPARE
        reasons.append(
            {
                "code": "CONNECTION_WITHIN_BUFFER",
                "message": "Available interchange time covers passenger transfer estimate.",
            }
        )

    return RiskAssessment(
        assessment_id=f"assess_{uuid4().hex[:12]}",
        evaluated_at=now,
        method=AssessmentMethod.INTERVAL,
        risk_level=risk_level,
        miss_probability=None,
        evidence_quality=quality,
        inbound_arrival=arr_in,
        outbound_departure=dep_out,
        available_seconds=available_sec,
        transfer=transfer,
        buffer_seconds=buffer_sec,
        buffer_range_seconds=BufferRange(min=buffer_min_sec, max=buffer_max_sec),
        latest_feasible_arrival=latest_feasible,
        conservative_latest_arrival=conservative_latest,
        reasons=reasons,
        recommended_action=action,
    )
