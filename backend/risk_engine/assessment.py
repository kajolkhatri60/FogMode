from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from backend.models.assessment import (
    AssessmentMethod,
    BufferRange,
    EvidenceQuality,
    RecommendedAction,
    RiskAssessment,
    RiskLevel,
    RiskReason,
    TransferBasis,
    TransferEstimate,
)
from backend.models.decision import TimeRange
from backend.models.journey import DataMode
from backend.models.railway import DataProvenance, Freshness, TrainSnapshot, TrainStatus


def assess_snapshots(
    inbound: TrainSnapshot,
    outbound: TrainSnapshot,
    *,
    transfer: TimeRange | None,
    now: datetime,
    data_mode: DataMode = DataMode.LIVE,
    arrival_uncertainty_seconds: int | None = None,
    departure_uncertainty_seconds: int | None = None,
    stale_after_seconds: int = 600,
    transfer_basis: TransferBasis | None = None,
    route_id: str | None = None,
    assessment_id: str | None = None,
    transfer_estimate_seconds: int | None = None,
) -> RiskAssessment:
    """Assess normalized interchange snapshots and return the API_CONTRACT assessment shape.

    Timing uncertainty is supplied only by validated calibration/provider bounds. Missing uncertainty
    prevents a NORMAL label; stale or un-timestamped live observations produce UNKNOWN.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("assessment time must be timezone-aware")
    if stale_after_seconds < 0:
        raise ValueError("stale_after_seconds cannot be negative")
    if inbound.station_code != outbound.station_code:
        return _unknown_assessment(
            now,
            transfer,
            transfer_basis,
            route_id,
            assessment_id,
            reasons=[
                RiskReason(
                    code="TRANSFER_UNKNOWN",
                    message="The normalized train snapshots are not for the same interchange station.",
                )
            ],
        )
    reasons: list[RiskReason] = []
    is_timetable = inbound.source == "TIMETABLE" and outbound.source == "TIMETABLE"
    if is_timetable:
        reasons.append(
            RiskReason(
                code="SERVICE_DAYS_UNVERIFIED",
                message="The supplied timetable does not confirm that this service operates on the requested date.",
            )
        )
    qualities: list[EvidenceQuality] = []
    for label, snapshot in (("inbound", inbound), ("outbound", outbound)):
        freshness = _effective_freshness(
            snapshot, now, stale_after_seconds, is_timetable
        )
        if freshness != Freshness.FRESH:
            reasons.append(
                RiskReason(
                    code="STALE_DATA"
                    if freshness == Freshness.STALE
                    else "FRESHNESS_UNKNOWN",
                    message=f"The {label} train observation is {freshness.value.lower()}; a current connection assessment is unavailable.",
                )
            )
            qualities.append(EvidenceQuality.INSUFFICIENT)
        elif (
            snapshot.source == "TIMETABLE"
            or snapshot.timing_provenance == DataProvenance.SCHEDULED
            or is_timetable
        ):
            qualities.append(EvidenceQuality.LIMITED)
            reasons.append(
                RiskReason(
                    code="SCHEDULE_ONLY",
                    message=f"The {label} timing is timetable evidence, not live running confirmation.",
                )
            )
        elif snapshot.timing_provenance == DataProvenance.UNKNOWN:
            qualities.append(EvidenceQuality.INSUFFICIENT)
            reasons.append(
                RiskReason(
                    code="PROVENANCE_UNKNOWN",
                    message=f"The {label} timing has no known source provenance.",
                )
            )
        else:
            qualities.append(EvidenceQuality.SUFFICIENT)
        if (
            snapshot.platform is None
            or snapshot.platform_provenance == DataProvenance.UNKNOWN
        ):
            if qualities[-1] == EvidenceQuality.SUFFICIENT:
                qualities[-1] = EvidenceQuality.LIMITED
            reasons.append(
                RiskReason(
                    code="PLATFORM_UNKNOWN",
                    message=f"The {label} platform is not confirmed; transfer time may vary.",
                )
            )
        if (
            snapshot.status == TrainStatus.UNKNOWN
            and qualities[-1] == EvidenceQuality.SUFFICIENT
        ):
            qualities[-1] = EvidenceQuality.LIMITED
            reasons.append(
                RiskReason(
                    code="SERVICE_STATUS_UNKNOWN",
                    message=f"The {label} service status is not confirmed.",
                )
            )

    if any(q == EvidenceQuality.INSUFFICIENT for q in qualities):
        return _unknown_assessment(
            now,
            transfer,
            transfer_basis,
            route_id,
            assessment_id,
            reasons=reasons,
            inbound_arrival=_arrival_time(inbound),
            outbound_departure=_departure_time(outbound),
        )

    terminal = None
    if inbound.status == TrainStatus.CANCELLED:
        terminal = ("SERVICE_CANCELLED", "The inbound service is cancelled.")
    elif outbound.status == TrainStatus.CANCELLED:
        terminal = ("SERVICE_CANCELLED", "The connecting service is cancelled.")
    elif (
        outbound.status == TrainStatus.DEPARTED or outbound.actual_departure is not None
    ):
        terminal = ("CONNECTION_DEPARTED", "The connecting train has already departed.")
    if terminal:
        reasons.append(RiskReason(code=terminal[0], message=terminal[1]))
        return _terminal_assessment(
            now,
            inbound,
            outbound,
            transfer,
            transfer_basis,
            route_id,
            assessment_id,
            reasons,
        )

    arrival, departure = _arrival_time(inbound), _departure_time(outbound)
    if arrival is None or departure is None:
        missing = "TIMING_UNKNOWN"
        msg = "A usable dated arrival or departure time is missing."
        reasons.append(RiskReason(code=missing, message=msg))
        return _unknown_assessment(
            now,
            transfer,
            transfer_basis,
            route_id,
            assessment_id,
            reasons,
            inbound_arrival=arrival,
            outbound_departure=departure,
        )
    available = int(
        (departure.astimezone(UTC) - arrival.astimezone(UTC)).total_seconds()
    )
    if available < 0:
        reasons.append(
            RiskReason(
                code="NO_FEASIBLE_TRANSFER",
                message="The connecting departure is before the inbound arrival.",
            )
        )
        return _terminal_assessment(
            now,
            inbound,
            outbound,
            transfer,
            transfer_basis,
            route_id,
            assessment_id,
            reasons,
        )
    if outbound.status != TrainStatus.DEPARTED and departure.astimezone(
        UTC
    ) <= now.astimezone(UTC):
        reasons.append(
            RiskReason(
                code="DEPARTURE_STATUS_UNKNOWN",
                message="The expected departure time has passed, but departure is not confirmed.",
            )
        )
        return _unknown_assessment(
            now,
            transfer,
            transfer_basis,
            route_id,
            assessment_id,
            reasons,
            arrival,
            departure,
        )
    if inbound.status not in (
        TrainStatus.ARRIVED,
        TrainStatus.DEPARTED,
    ) and arrival.astimezone(UTC) <= now.astimezone(UTC):
        reasons.append(
            RiskReason(
                code="ARRIVAL_STATUS_UNKNOWN",
                message="The expected arrival time has passed, but arrival is not confirmed.",
            )
        )
        return _unknown_assessment(
            now,
            transfer,
            transfer_basis,
            route_id,
            assessment_id,
            reasons,
            arrival,
            departure,
        )
    if transfer is None:
        reasons.append(
            RiskReason(
                code="TRANSFER_UNKNOWN",
                message="No verified transfer-time range is available.",
            )
        )
        return _unknown_assessment(
            now,
            None,
            TransferBasis.UNKNOWN,
            route_id,
            assessment_id,
            reasons,
            arrival,
            departure,
        )
    if (
        arrival_uncertainty_seconds is not None and arrival_uncertainty_seconds < 0
    ) or (
        departure_uncertainty_seconds is not None and departure_uncertainty_seconds < 0
    ):
        reasons.append(
            RiskReason(
                code="TIMING_UNCERTAIN",
                message="Timing uncertainty bounds are invalid.",
            )
        )
        return _unknown_assessment(
            now,
            transfer,
            transfer_basis,
            route_id,
            assessment_id,
            reasons,
            arrival,
            departure,
        )

    transfer_estimate = (
        transfer_estimate_seconds
        if transfer_estimate_seconds is not None
        else round((transfer.low_minutes + transfer.high_minutes) * 30)
    )
    transfer_min = round(transfer.low_minutes * 60)
    transfer_max = round(transfer.high_minutes * 60)
    uncertainty_known = (
        arrival_uncertainty_seconds is not None
        and departure_uncertainty_seconds is not None
    )
    arrival_u = arrival_uncertainty_seconds or 0
    departure_u = departure_uncertainty_seconds or 0
    buffer_min = available - arrival_u - departure_u - transfer_max
    buffer_max = available + arrival_u + departure_u - transfer_min
    point_buffer = available - transfer_estimate
    limited = (
        data_mode != DataMode.LIVE
        or is_timetable
        or transfer_basis == TransferBasis.FALLBACK
        or any(q == EvidenceQuality.LIMITED for q in qualities)
        or not uncertainty_known
    )
    if transfer_basis == TransferBasis.FALLBACK:
        reasons.append(
            RiskReason(
                code="TRANSFER_FALLBACK",
                message=(
                    "Transfer duration is estimated without "
                    "a verified station route."
                ),
            )
        )

    if not uncertainty_known:
        reasons.append(
            RiskReason(
                code="TIMING_UNCERTAIN",
                message=(
                    "Timing uncertainty is unavailable. The displayed "
                    "buffer is a point estimate, not a confidence interval."
                ),
            )
        )
    if buffer_min > 0 and uncertainty_known and not limited:
        level, action = (
            RiskLevel.NORMAL,
            RecommendedAction.NAVIGATE
            if transfer_basis == TransferBasis.GUIDED
            else RecommendedAction.NONE,
        )
        quality = EvidenceQuality.SUFFICIENT
    elif not uncertainty_known and available < transfer_min:
        level, action, quality = (
            RiskLevel.HIGH_RISK,
            RecommendedAction.CHECK_PLAN_B,
            EvidenceQuality.LIMITED,
        )
        reasons.append(
            RiskReason(
                code="PREDICTED_TRANSFER_SHORTFALL",
                message=(
                    "The predicted transfer window is shorter than "
                    "the minimum estimated transfer duration. "
                    "Train timings may still change."
                ),
            )
        )
    elif buffer_max < 0 and uncertainty_known:
        level, action, quality = (
            RiskLevel.HIGH_RISK,
            RecommendedAction.CHECK_PLAN_B,
            EvidenceQuality.LIMITED if limited else EvidenceQuality.SUFFICIENT,
        )
        reasons.append(
            RiskReason(
                code="NO_FEASIBLE_TRANSFER",
                message="The conservative transfer range exceeds the available time.",
            )
        )
    else:
        level, action, quality = (
            RiskLevel.CAUTION,
            RecommendedAction.REVIEW_RESCUE,
            EvidenceQuality.LIMITED if limited else EvidenceQuality.SUFFICIENT,
        )
        reasons.append(
            RiskReason(
                code=(
                    "SHORT_TRANSFER_BUFFER"
                    if buffer_min <= 0
                    else "EVIDENCE_LIMITED"
                ),
                message=(
                    "The estimated transfer buffer is tight or uncertain."
                    if buffer_min <= 0
                    else "The predicted buffer is positive, but evidence is limited."
                ),
            )
        )
    if is_timetable and level == RiskLevel.NORMAL:
        level, action, quality = (
            RiskLevel.CAUTION,
            RecommendedAction.VERIFY_INFORMATION,
            EvidenceQuality.LIMITED,
        )
        reasons.append(
            RiskReason(
                code="SCHEDULE_ONLY",
                message="Timetable-only evidence cannot confirm current running.",
            )
        )
    conservative_departure = departure - timedelta(seconds=departure_u)
    return RiskAssessment(
        assessment_id=assessment_id or str(uuid4()),
        evaluated_at=now,
        method=AssessmentMethod.INTERVAL,
        risk_level=level,
        miss_probability=None,
        evidence_quality=quality,
        inbound_arrival=arrival,
        outbound_departure=departure,
        available_seconds=available,
        transfer=TransferEstimate(
            estimate_seconds=transfer_estimate,
            min_seconds=transfer_min,
            max_seconds=transfer_max,
            basis=transfer_basis or TransferBasis.FALLBACK,
            route_id=route_id,
        ),
        buffer_seconds=point_buffer,
        buffer_range_seconds=(
            BufferRange(min=buffer_min, max=buffer_max)
            if uncertainty_known
            else None
        ),
        latest_feasible_arrival=departure - timedelta(seconds=transfer_estimate),
        conservative_latest_arrival=(
            conservative_departure - timedelta(seconds=transfer_max)
            if uncertainty_known
            else None
        ),
        reasons=reasons,
        recommended_action=action,
    )


def _effective_freshness(
    snapshot: TrainSnapshot, now: datetime, stale_after_seconds: int, is_timetable: bool
) -> Freshness:
    if is_timetable:
        return Freshness.FRESH
    if snapshot.freshness == Freshness.STALE:
        return Freshness.STALE
    if snapshot.source_updated_at is None:
        return Freshness.UNKNOWN
    age = (
        now.astimezone(UTC) - snapshot.source_updated_at.astimezone(UTC)
    ).total_seconds()
    if age < -120:
        return Freshness.UNKNOWN
    if age > stale_after_seconds:
        return Freshness.STALE
    return Freshness.FRESH


def _arrival_time(snapshot: TrainSnapshot) -> datetime | None:
    if snapshot.status in (TrainStatus.ARRIVED, TrainStatus.DEPARTED):
        return snapshot.actual_arrival
    if snapshot.status == TrainStatus.SCHEDULED and snapshot.expected_arrival is None:
        return (
            snapshot.scheduled_arrival
            if snapshot.timing_provenance == DataProvenance.SCHEDULED
            else None
        )
    return snapshot.expected_arrival


def _departure_time(snapshot: TrainSnapshot) -> datetime | None:
    if snapshot.actual_departure is not None:
        return snapshot.actual_departure
    if snapshot.status == TrainStatus.SCHEDULED and snapshot.expected_departure is None:
        return (
            snapshot.scheduled_departure
            if snapshot.timing_provenance == DataProvenance.SCHEDULED
            else None
        )
    return snapshot.expected_departure


def _unknown_assessment(
    now,
    transfer,
    basis,
    route_id,
    assessment_id,
    reasons=None,
    inbound_arrival=None,
    outbound_departure=None,
):
    transfer_model = TransferEstimate(
        basis=basis or TransferBasis.UNKNOWN, route_id=route_id
    )
    if transfer is not None:
        transfer_model = TransferEstimate(
            estimate_seconds=round((transfer.low_minutes + transfer.high_minutes) * 30),
            min_seconds=round(transfer.low_minutes * 60),
            max_seconds=round(transfer.high_minutes * 60),
            basis=basis or TransferBasis.FALLBACK,
            route_id=route_id,
        )
    available = None
    if inbound_arrival is not None and outbound_departure is not None:
        available = int(
            (
                outbound_departure.astimezone(UTC) - inbound_arrival.astimezone(UTC)
            ).total_seconds()
        )
    return RiskAssessment(
        assessment_id=assessment_id or str(uuid4()),
        evaluated_at=now,
        method=AssessmentMethod.INSUFFICIENT_DATA,
        risk_level=RiskLevel.UNKNOWN,
        evidence_quality=EvidenceQuality.INSUFFICIENT,
        inbound_arrival=inbound_arrival,
        outbound_departure=outbound_departure,
        available_seconds=available,
        transfer=transfer_model,
        reasons=reasons
        or [
            RiskReason(
                code="TIMING_UNKNOWN",
                message="Insufficient evidence to assess the connection.",
            )
        ],
        recommended_action=RecommendedAction.VERIFY_INFORMATION,
    )


def _terminal_assessment(
    now, inbound, outbound, transfer, basis, route_id, assessment_id, reasons
):
    arrival, departure = _arrival_time(inbound), _departure_time(outbound)
    result = _unknown_assessment(
        now, transfer, basis, route_id, assessment_id, reasons, arrival, departure
    )
    if arrival is not None and departure is not None:
        result.available_seconds = int(
            (departure.astimezone(UTC) - arrival.astimezone(UTC)).total_seconds()
        )
        if transfer is not None:
            estimate = round((transfer.low_minutes + transfer.high_minutes) * 30)
            result.buffer_seconds = result.available_seconds - estimate
            # A terminal connection must not expose an actionable
            # deadline or an uncalibrated timing interval.
    result.method = AssessmentMethod.INTERVAL
    result.risk_level = RiskLevel.LIKELY_INFEASIBLE
    result.evidence_quality = EvidenceQuality.LIMITED
    result.recommended_action = RecommendedAction.CHECK_PLAN_B
    return result


def assess_connection(
    inbound: TrainSnapshot, outbound: TrainSnapshot, **kwargs
) -> RiskAssessment:
    """Public decision-engine entry point; output always serializes to API_CONTRACT assessment."""
    return assess_snapshots(inbound, outbound, **kwargs)
