"""Validated switching of a monitored replay connection."""

from datetime import datetime, timedelta

from backend.models.assessment import RiskLevel
from backend.models.dashboard import JourneyResponse, ResolvedJourneyLeg
from backend.models.journey import DataMode, JourneyStatus
from backend.models.railway import TrainSnapshot
from backend.services.decision_bridge import build_risk_assessment
from backend.services.journey_updates import with_update_history
from backend.services.railway_refresh import EvidenceMode, RailwayEvidence
from backend.services.rescue_service import (
    alternative_option_id,
    build_rescue_plan,
    timetable_tracking,
)
from backend.services.timetable_service import alternative_services


class InvalidSwitchError(Exception):
    """The requested replacement cannot safely be selected."""


def prepare_switch(
    journey: JourneyResponse,
    option_id: str,
    now: datetime,
) -> JourneyResponse:
    """Resolve a server-approved alternative and reassess the connection."""

    if journey.status != JourneyStatus.ACTIVE:
        raise InvalidSwitchError("Journey is not active.")

    replay = journey.data_mode == DataMode.REPLAY
    if not replay and not timetable_tracking(journey):
        raise InvalidSwitchError(
            "Only replay and timetable-only monitoring can switch."
        )

    plan = build_rescue_plan(journey, now=now)

    option = next(
        (
            item
            for item in plan.options
            if item.option_id == option_id
            and item.kind == "ALTERNATE_TRAIN"
            and (item.feasible if replay else item.selectable)
        ),
        None,
    )

    if option is None:
        raise InvalidSwitchError("Alternative is unavailable or outdated.")

    assessment_now = journey.assessment.evaluated_at if replay else now

    arrival = journey.assessment.inbound_arrival
    transfer = journey.assessment.transfer.max_seconds

    if replay and (arrival is None or transfer is None):
        raise InvalidSwitchError("Insufficient transfer evidence.")

    ready = assessment_now

    if (
        arrival is not None
        and transfer is not None
        and (replay or journey.assessment.risk_level != RiskLevel.UNKNOWN)
    ):
        ready = max(
            ready,
            arrival + timedelta(seconds=transfer),
        )

    selected = None

    for leg in alternative_services(journey, ready):
        candidate_id = alternative_option_id(
            journey,
            leg.train_number,
            leg.from_station,
            leg.to_station,
            leg.scheduled_departure,
            leg.scheduled_arrival,
        )

        if candidate_id == option_id:
            selected = leg
            break

    if selected is None:
        raise InvalidSwitchError("Alternative could not be revalidated.")

    inbound = journey.legs[0]

    if inbound.interchange_snapshot is None:
        raise InvalidSwitchError("Incoming train evidence is missing.")

    # The replacement is explicitly synthetic. Its physical platform
    # and coach position are unknown.
    snapshot = TrainSnapshot.model_validate(
        {
            **selected.from_snapshot,
            "expected_departure": selected.scheduled_departure,
            "timing_provenance": "PREDICTED",
            "platform": None,
            "platform_provenance": "UNKNOWN",
            "source": "REPLAY_TIMETABLE",
            "source_updated_at": assessment_now,
            "fetched_at": assessment_now,
            "freshness": "FRESH",
        }
        if replay
        else selected.from_snapshot
    )

    outbound = ResolvedJourneyLeg(
        train_number=selected.train_number,
        origin_start_date=selected.origin_start_date,
        from_station=selected.from_station,
        to_station=selected.to_station,
        from_stop_sequence=selected.from_stop_sequence,
        to_stop_sequence=selected.to_stop_sequence,
        scheduled_departure=selected.scheduled_departure,
        scheduled_arrival=selected.scheduled_arrival,
        coach=None,
        interchange_snapshot=snapshot,
    )

    assessment = build_risk_assessment(
        now=assessment_now,
        data_mode=journey.data_mode,
        passenger_profile=journey.passenger_profile,
        evidences=(
            RailwayEvidence(
                snapshot=inbound.interchange_snapshot,
                mode=EvidenceMode.LIVE if replay else EvidenceMode.CACHED,
                reason="REPLAY_INBOUND" if replay else "UNVERIFIED_TIMETABLE",
            ),
            RailwayEvidence(
                snapshot=snapshot,
                mode=EvidenceMode.LIVE if replay else EvidenceMode.CACHED,
                reason="REPLAY_ALTERNATIVE" if replay else "UNVERIFIED_TIMETABLE",
            ),
        ),
        # Synthetic timing assumptions, not calibrated real-world errors.
        arrival_uncertainty_seconds=60 if replay else None,
        departure_uncertainty_seconds=60 if replay else None,
    )

    if replay and (
        assessment.risk_level
        not in {
            RiskLevel.NORMAL,
            RiskLevel.CAUTION,
        }
        or assessment.buffer_range_seconds is None
        or assessment.buffer_range_seconds.min <= 0
    ):
        raise InvalidSwitchError(
            "Replacement does not provide a positive conservative buffer."
        )

    if not replay and (
        snapshot.source != "TIMETABLE"
        or selected.scheduled_departure <= now
        or selected.scheduled_departure > journey.created_at + timedelta(days=7)
        or selected.scheduled_departure <= inbound.scheduled_arrival
        or (
            assessment.available_seconds is not None
            and assessment.transfer.max_seconds is not None
            and assessment.available_seconds <= assessment.transfer.max_seconds
        )
    ):
        raise InvalidSwitchError("Replacement is not a valid timetable connection.")

    updated = journey.model_copy(
        update={
            "version": journey.version + 1,
            "legs": [inbound, outbound],
            "assessment": assessment,
            "updated_at": max(now, journey.updated_at),
            "next_evaluation_at": (
                now + timedelta(seconds=60)
                if replay
                else max(
                    now + timedelta(seconds=60),
                    selected.scheduled_departure - timedelta(hours=2),
                )
            ),
            "latest_alert": None,
        }
    )

    return JourneyResponse.model_validate_json(
        with_update_history(journey, updated).model_dump_json()
    )
