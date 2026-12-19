"""Validated switching of a monitored replay connection."""

from datetime import datetime, timedelta

from backend.models.assessment import RiskLevel
from backend.models.dashboard import JourneyResponse, ResolvedJourneyLeg
from backend.models.journey import DataMode, JourneyStatus
from backend.models.railway import TrainSnapshot
from backend.services.decision_bridge import build_risk_assessment
from backend.services.railway_refresh import EvidenceMode, RailwayEvidence
from backend.services.rescue_service import (
    alternative_option_id,
    build_rescue_plan,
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

    if journey.data_mode != DataMode.REPLAY:
        raise InvalidSwitchError("Switching is currently replay-only.")

    plan = build_rescue_plan(journey, now=now)

    option = next(
        (
            item
            for item in plan.options
            if item.option_id == option_id
            and item.kind == "ALTERNATE_TRAIN"
            and item.feasible
        ),
        None,
    )

    if option is None:
        raise InvalidSwitchError("Alternative is unavailable or outdated.")

    assessment_now = journey.assessment.evaluated_at

    arrival = journey.assessment.inbound_arrival
    transfer = journey.assessment.transfer.max_seconds

    if arrival is None or transfer is None:
        raise InvalidSwitchError("Insufficient transfer evidence.")

    ready = max(
        assessment_now,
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
        data_mode=DataMode.REPLAY,
        passenger_profile=journey.passenger_profile,
        evidences=(
            RailwayEvidence(
                snapshot=inbound.interchange_snapshot,
                mode=EvidenceMode.LIVE,
                reason="REPLAY_INBOUND",
            ),
            RailwayEvidence(
                snapshot=snapshot,
                mode=EvidenceMode.LIVE,
                reason="REPLAY_ALTERNATIVE",
            ),
        ),
        # Synthetic timing assumptions, not calibrated real-world errors.
        arrival_uncertainty_seconds=60,
        departure_uncertainty_seconds=60,
    )

    if (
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

    updated = journey.model_copy(
        update={
            "version": journey.version + 1,
            "legs": [inbound, outbound],
            "assessment": assessment,
            "updated_at": max(now, journey.updated_at),
            "next_evaluation_at": now + timedelta(seconds=60),
            "latest_alert": None,
        }
    )

    return JourneyResponse.model_validate_json(updated.model_dump_json())
