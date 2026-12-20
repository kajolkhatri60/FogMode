from itertools import pairwise
from pathlib import Path

import pytest

from backend.models.dashboard import JourneyResponse
from backend.services.navigation_service import navigation_route
from backend.services.replay_resolver import JourneyDataUnavailableError

QUERY = {
    "station": "KYN",
    "from_platform": "2",
    "to_platform": "7",
    "data_mode": "REPLAY",
    "avoid_stairs": "false",
}


@pytest.fixture
def journey():
    return JourneyResponse.model_validate_json(
        Path("data/scenarios/journey_normal.json").read_text()
    )


def test_route_geometry_is_continuous():
    result = navigation_route(QUERY)

    assert result["segments"]
    assert result["path"][0] == "P2"
    assert result["path"][-1] == "P7"

    for a, b in pairwise(result["segments"]):
        assert a["to"] == b["from"]
        assert a["scene_points"][-1] == b["scene_points"][0]

    assert any(
        point[1] > 5
        for segment in result["segments"]
        for point in segment["scene_points"]
    )

    assert (
        sum(segment["duration_seconds"] for segment in result["segments"])
        == result["duration_seconds"]
    )


def test_accessible_route_has_no_stairs():
    result = navigation_route({**QUERY, "avoid_stairs": "true"})

    assert result["stairs_excluded"]
    assert result["segments"]
    assert all(segment["accessible"] for segment in result["segments"])
    assert all(segment["mode"] != "stairs" for segment in result["segments"])


def test_route_recalculates_from_checkpoint():
    result = navigation_route(
        {
            **QUERY,
            "start_node": "BRIDGE",
            "to_platform": "4",
        }
    )

    assert result["path"][0] == "BRIDGE"
    assert result["path"][-1] == "P4"


def test_navigation_uses_stored_passenger_profile(journey):
    result = navigation_route(QUERY, journey=journey)

    assert result["journey_id"] == journey.journey_id
    assert result["journey_version"] == journey.version
    assert result["personalized_transfer_seconds"] is not None
    assert result["connection_assessment"] is not None

    assert (
        result["connection_assessment"]["transfer"]["estimate_seconds"]
        == result["personalized_transfer_seconds"]
    )


def test_wheelchair_cannot_override_accessibility(journey):
    profile = journey.passenger_profile.model_copy(
        update={
            "mobility": type(journey.passenger_profile.mobility)("WHEELCHAIR"),
        }
    )

    accessible_journey = journey.model_copy(update={"passenger_profile": profile})

    result = navigation_route(QUERY, journey=accessible_journey)

    assert result["stairs_excluded"]
    assert all(segment["accessible"] for segment in result["segments"])


def test_platform_change_produces_separate_assessment(journey):
    result = navigation_route(
        {**QUERY, "to_platform": "4"},
        journey=journey,
    )

    assert result["scenario_preview"]
    assert result["path"][-1] == "P4"
    assert result["connection_assessment"] is not None


def test_replay_geometry_not_used_for_live_navigation():
    with pytest.raises(JourneyDataUnavailableError):
        navigation_route({**QUERY, "data_mode": "LIVE"})


def test_same_platform_route():
    result = navigation_route({**QUERY, "to_platform": "2"})

    assert result["path"] == ["P2"]
    assert result["duration_seconds"] == 0
    assert result["segments"] == []
