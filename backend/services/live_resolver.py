"""Compose replay and quota-guarded live/cached journey resolution."""

from __future__ import annotations

from datetime import datetime, timedelta

from backend.models.dashboard import JourneyResponse, ResolvedJourneyLeg
from backend.models.journey import (
    CreateJourneyRequest,
    DataMode,
    JourneyLegInput,
    JourneyStatus,
)
from backend.models.railway import TrainRunIdentity, TrainSnapshot
from backend.services.decision_bridge import build_risk_assessment
from backend.services.railway_refresh import (
    EvidenceMode,
    RailwayEvidence,
    RailwayRefreshService,
)
from backend.services.replay_resolver import (
    InvalidConnectionError,
    JourneyDataUnavailableError,
    ReplayJourneyResolver,
)
from backend.services.timetable_resolver import resolve_timetable_journey


def _effective_mode(evidences: tuple[RailwayEvidence, RailwayEvidence]) -> DataMode:
    if any(item.mode == EvidenceMode.UNAVAILABLE for item in evidences):
        raise JourneyDataUnavailableError(
            "Required live railway evidence is unavailable."
        )
    if any(item.mode == EvidenceMode.CACHED for item in evidences):
        return DataMode.CACHED
    return DataMode.LIVE


def _matches_train_run(
    snapshot: TrainSnapshot,
    leg: JourneyLegInput,
) -> bool:
    return (
        snapshot.train_number == leg.train_number
        and snapshot.origin_start_date == leg.origin_start_date
    )


def _resolve_endpoint(
    snapshots: tuple[TrainSnapshot, ...],
    leg: JourneyLegInput,
    station_code: str,
    sequence: int | None,
) -> TrainSnapshot:
    """Resolve exactly one dated passenger stop."""

    matches = [
        snapshot
        for snapshot in snapshots
        if _matches_train_run(snapshot, leg)
        and snapshot.station_code == station_code
        and (sequence is None or snapshot.stop_sequence == sequence)
    ]

    if not matches:
        raise JourneyDataUnavailableError(
            "Required station is missing from railway route evidence."
        )

    if len(matches) != 1:
        raise InvalidConnectionError(
            "Ambiguous station occurrence; stop sequence is required."
        )

    return matches[0]


def _resolve_leg(
    leg: JourneyLegInput,
    evidence: RailwayEvidence,
    *,
    inbound: bool,
) -> ResolvedJourneyLeg:
    """Build a complete itinerary leg using shared route evidence."""

    snapshot = evidence.snapshot

    if snapshot is None or not _matches_train_run(snapshot, leg):
        raise JourneyDataUnavailableError(
            "Interchange evidence does not match the dated train run."
        )

    if not evidence.run_snapshots:
        raise JourneyDataUnavailableError(
            "Complete train route evidence is unavailable."
        )

    origin = _resolve_endpoint(
        evidence.run_snapshots,
        leg,
        leg.from_station,
        leg.from_stop_sequence,
    )

    destination = _resolve_endpoint(
        evidence.run_snapshots,
        leg,
        leg.to_station,
        leg.to_stop_sequence,
    )

    if origin.stop_sequence is None or destination.stop_sequence is None:
        raise JourneyDataUnavailableError("Train route order cannot be verified.")

    if origin.stop_sequence >= destination.stop_sequence:
        raise InvalidConnectionError("Destination must follow the boarding station.")

    interchange = destination if inbound else origin

    if (
        snapshot.station_code != interchange.station_code
        or snapshot.stop_sequence != interchange.stop_sequence
    ):
        raise JourneyDataUnavailableError(
            "Interchange evidence does not match the requested stop."
        )

    departure = origin.scheduled_departure
    arrival = destination.scheduled_arrival

    if departure is None or arrival is None:
        raise JourneyDataUnavailableError(
            "Complete scheduled journey times are unavailable."
        )

    if arrival < departure:
        raise JourneyDataUnavailableError(
            "Railway timetable contains inconsistent journey times."
        )

    leg_data = leg.model_dump()

    leg_data.update(
        from_stop_sequence=origin.stop_sequence,
        to_stop_sequence=destination.stop_sequence,
    )

    return ResolvedJourneyLeg(
        **leg_data,
        scheduled_departure=departure,
        scheduled_arrival=arrival,
        interchange_snapshot=snapshot,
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

        if request.data_mode == "TIMETABLE":
            return resolve_timetable_journey(request, journey_id, now)

        if request.data_mode != DataMode.LIVE:
            raise JourneyDataUnavailableError("Unsupported journey data mode.")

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

        unavailable = [
            ev
            for ev in (ev_in, ev_out)
            if ev.mode == EvidenceMode.UNAVAILABLE or ev.snapshot is None
        ]

        if unavailable:
            retry_epochs = [
                ev.refresh_after_epoch
                for ev in unavailable
                if ev.refresh_after_epoch is not None
            ]
            now_epoch = int(now.timestamp())
            retry_after = (
                max(1, max(retry_epochs) - now_epoch) if retry_epochs else None
            )
            raise JourneyDataUnavailableError(
                "Live railway snapshots are missing for connection.",
                retry_after_seconds=retry_after,
            )

        effective_mode = _effective_mode((ev_in, ev_out))

        resolved_legs = [
            _resolve_leg(leg_in, ev_in, inbound=True),
            _resolve_leg(leg_out, ev_out, inbound=False),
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
