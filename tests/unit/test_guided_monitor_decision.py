from pathlib import Path

from backend.models.dashboard import JourneyResponse
from backend.models.journey import DataMode
from backend.services.monitor_worker import guided_replay_assessment


def load_journey():
    return JourneyResponse.model_validate_json(
        Path("data/scenarios/journey_normal.json").read_text()
    )


def test_monitor_uses_guided_transfer_estimate():
    journey = load_journey()

    result = guided_replay_assessment(journey)

    assert result is not None
    assert result.transfer.basis.value == "GUIDED"
    assert result.transfer.estimate_seconds is not None
    assert result.transfer.estimate_seconds > 0


def test_monitor_never_uses_replay_geometry_for_live_data():
    journey = load_journey().model_copy(update={"data_mode": DataMode.LIVE})

    assert guided_replay_assessment(journey) is None


def test_monitor_does_not_invent_unsupported_platform_route():
    journey = load_journey()

    inbound = journey.legs[0]
    snapshot = inbound.interchange_snapshot

    assert snapshot is not None

    inbound = inbound.model_copy(
        update={"interchange_snapshot": snapshot.model_copy(update={"platform": "99"})}
    )

    journey = journey.model_copy(update={"legs": [inbound, journey.legs[1]]})

    assert guided_replay_assessment(journey) is None
