"""Compose replay and quota-guarded live/cached journey resolution."""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import uuid4

from backend.models.assessment import (
    AssessmentMethod,
    EvidenceQuality,
    RecommendedAction,
    RiskAssessment,
    RiskLevel,
    RiskReason,
    TransferBasis,
    TransferEstimate,
)
from backend.models.dashboard import JourneyResponse, ResolvedJourneyLeg
from backend.models.journey import (
    CreateJourneyRequest,
    DataMode,
    JourneyStatus,
)
from backend.models.railway import TrainRunIdentity
from backend.services.decision_bridge import build_risk_assessment
from backend.services.railway_refresh import (
    EvidenceMode,
    RailwayEvidence,
    RailwayRefreshService,
)
from backend.services.replay_resolver import (
    JourneyDataUnavailableError,
    ReplayJourneyResolver,
)


def _effective_mode(evidences: tuple[RailwayEvidence, RailwayEvidence]) -> DataMode:
    if any(item.mode == EvidenceMode.UNAVAILABLE for item in evidences):
        raise JourneyDataUnavailableError(
            "Required live railway evidence is unavailable."
        )
    if any(item.mode == EvidenceMode.CACHED for item in evidences):
        return DataMode.CACHED
    return DataMode.LIVE


def _initial_unknown_assessment(
    now: datetime,
    evidences: tuple[RailwayEvidence, RailwayEvidence],
) -> RiskAssessment:
    reasons = [
        RiskReason(
            code="LIVE_EVIDENCE_UNVERIFIED",
            message=(
                f"Leg {idx + 1} resolved via {ev.mode.value.lower()} "
                f"evidence ({ev.reason}); full transfer risk evaluation is pending."
            ),
        )
        for idx, ev in enumerate(evidences)
    ]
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


class CompositeJourneyResolver:
    """Route REPLAY to the fixture resolver and gate LIVE behind refresh."""

    def __init__(
        self,
        replay_resolver: ReplayJourneyResolver,
        refresh_service: RailwayRefreshService | None = None,
        live_enabled: bool = False,
    ) -> None:
        self.replay_resolver = replay_resolver
        self.refresh_service = refresh_service
        self.live_enabled = live_enabled

    def __call__(
        self,
        request: CreateJourneyRequest,
        journey_id: str,
        now: datetime,
    ) -> JourneyResponse:
        if request.data_mode == DataMode.REPLAY:
            return self.replay_resolver(request, journey_id, now)

        if request.data_mode != DataMode.LIVE:
            raise JourneyDataUnavailableError(
                "Unsupported journey data mode."
            )

        if not self.live_enabled or self.refresh_service is None:
            raise JourneyDataUnavailableError(
                "Live journey resolution is not available yet."
            )

        leg_in, leg_out = request.legs[0], request.legs[1]
        run_in = TrainRunIdentity(
            train_number=leg_in.train_number,
            origin_start_date=leg_in.origin_start_date,
        )
        run_out = TrainRunIdentity(
            train_number=leg_out.train_number,
            origin_start_date=leg_out.origin_start_date,
        )

        ev_in = self.refresh_service.get_evidence(
            run=run_in,
            station_code=request.connection_station,
            stop_sequence=leg_in.to_stop_sequence,
        )
        ev_out = self.refresh_service.get_evidence(
            run=run_out,
            station_code=request.connection_station,
            stop_sequence=leg_out.from_stop_sequence,
        )

        effective_mode = _effective_mode((ev_in, ev_out))
        snap_in = ev_in.snapshot
        snap_out = ev_out.snapshot
        if snap_in is None or snap_out is None:
            retry_epochs = [
                ev.refresh_after_epoch
                for ev in (ev_in, ev_out)
                if getattr(ev, "refresh_after_epoch", None) is not None
            ]
            now_epoch = int(now.timestamp())
            retry_after = (
                max(1, max(retry_epochs) - now_epoch)
                if retry_epochs
                else None
            )
            raise JourneyDataUnavailableError(
                "Live railway snapshots are missing for connection.",
                retry_after_seconds=retry_after,
            )

        sched_in_arr = snap_in.scheduled_arrival or snap_in.expected_arrival or now
        sched_in_dep = snap_in.scheduled_departure or sched_in_arr
        sched_out_arr = snap_out.scheduled_arrival or snap_out.expected_departure or now
        sched_out_dep = snap_out.scheduled_departure or sched_out_arr

        resolved_legs = [
            ResolvedJourneyLeg(
                train_number=leg_in.train_number,
                origin_start_date=leg_in.origin_start_date,
                from_station=leg_in.from_station,
                to_station=leg_in.to_station,
                from_stop_sequence=leg_in.from_stop_sequence,
                to_stop_sequence=leg_in.to_stop_sequence,
                coach=leg_in.coach,
                scheduled_departure=sched_in_dep,
                scheduled_arrival=sched_in_arr,
                interchange_snapshot=snap_in,
            ),
            ResolvedJourneyLeg(
                train_number=leg_out.train_number,
                origin_start_date=leg_out.origin_start_date,
                from_station=leg_out.from_station,
                to_station=leg_out.to_station,
                from_stop_sequence=leg_out.from_stop_sequence,
                to_stop_sequence=leg_out.to_stop_sequence,
                coach=leg_out.coach,
                scheduled_departure=sched_out_dep,
                scheduled_arrival=sched_out_arr,
                interchange_snapshot=snap_out,
            ),
        ]

        return JourneyResponse(
            journey_id=journey_id,
            version=1,
            status=JourneyStatus.ACTIVE,
            data_mode=effective_mode,
            connection_station=request.connection_station,
            legs=resolved_legs,
            passenger_profile=request.passenger_profile,
            created_at=now,
            updated_at=now,
            assessment=build_risk_assessment(
                now=now,
                data_mode=effective_mode,
                passenger_profile=request.passenger_profile,
                evidences=(ev_in, ev_out),
            ),
            next_evaluation_at=now + timedelta(seconds=120),
            latest_alert=None,
        )
