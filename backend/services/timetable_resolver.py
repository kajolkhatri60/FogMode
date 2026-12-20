"""Create journeys backed by dated, unverified timetable evidence."""

from datetime import datetime, timedelta

from backend.models.dashboard import (
    JourneyResponse,
    ResolvedJourneyLeg,
)
from backend.models.journey import (
    CreateJourneyRequest,
    DataMode,
    JourneyStatus,
)
from backend.models.railway import TrainSnapshot
from backend.services.decision_bridge import build_risk_assessment
from backend.services.railway_refresh import (
    EvidenceMode,
    RailwayEvidence,
)
from backend.services.replay_resolver import InvalidConnectionError
from backend.services.timetable_service import get_timetable


def resolve_timetable_journey(
    request: CreateJourneyRequest,
    journey_id: str,
    now: datetime,
) -> JourneyResponse:
    """Persist schedule candidates without claiming live running confirmation."""

    index = get_timetable("CACHED")

    legs = []
    evidences = []

    for position, supplied in enumerate(request.legs):
        if supplied.from_stop_sequence is None or supplied.to_stop_sequence is None:
            raise InvalidConnectionError(
                "Timetable creation requires exact stop sequences."
            )

        schedule = index.resolve_run_leg(
            train_number=supplied.train_number,
            origin_start_date=supplied.origin_start_date,
            from_station=supplied.from_station,
            to_station=supplied.to_station,
            from_stop_sequence=supplied.from_stop_sequence,
            to_stop_sequence=supplied.to_stop_sequence,
        )

        if schedule is None:
            raise InvalidConnectionError(
                "Requested dated train leg is not in the timetable."
            )

        snapshot = TrainSnapshot.model_validate(
            schedule.to_snapshot if position == 0 else schedule.from_snapshot
        )

        legs.append(
            ResolvedJourneyLeg(
                **supplied.model_dump(),
                scheduled_departure=schedule.scheduled_departure,
                scheduled_arrival=schedule.scheduled_arrival,
                interchange_snapshot=snapshot,
            )
        )

        evidences.append(
            RailwayEvidence(
                snapshot=snapshot,
                mode=EvidenceMode.CACHED,
                reason="UNVERIFIED_TIMETABLE",
            )
        )

    if legs[0].scheduled_arrival >= legs[1].scheduled_departure:
        raise InvalidConnectionError("Connecting train departs before inbound arrival.")

    departure = legs[1].scheduled_departure

    if departure <= now:
        raise InvalidConnectionError("The scheduled connection departure has passed.")

    if departure > now + timedelta(days=7):
        raise InvalidConnectionError(
            "Monitoring can be scheduled at most seven days ahead."
        )

    next_evaluation = max(
        now + timedelta(seconds=60),
        departure - timedelta(hours=2),
    )

    return JourneyResponse(
        journey_id=journey_id,
        version=1,
        status=JourneyStatus.ACTIVE,
        data_mode=DataMode.CACHED,
        connection_station=request.connection_station,
        legs=legs,
        passenger_profile=request.passenger_profile,
        assessment=build_risk_assessment(
            now=now,
            data_mode=DataMode.CACHED,
            passenger_profile=request.passenger_profile,
            evidences=(evidences[0], evidences[1]),
        ),
        created_at=now,
        updated_at=now,
        next_evaluation_at=next_evaluation,
        latest_alert=None,
    )
