import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.models.assessment import RiskLevel
from backend.models.dashboard import JourneyResponse
from backend.models.journey import CreateJourneyRequest, DataMode


SCENARIO_DIR = (
    Path(__file__).resolve().parents[2] / "data" / "scenarios"
)


def load_fixture(filename):
    return json.loads((SCENARIO_DIR / filename).read_text())


def test_create_journey_fixture():
    request = CreateJourneyRequest.model_validate(
        load_fixture("journey_request.json")
    )

    assert len(request.legs) == 2
    assert request.connection_station == "KYN"
    assert request.data_mode == DataMode.REPLAY


@pytest.mark.parametrize("filename,expected_risk", [
    ("journey_normal.json", RiskLevel.NORMAL),
    ("journey_high_risk.json", RiskLevel.HIGH_RISK),
    ("journey_infeasible.json", RiskLevel.LIKELY_INFEASIBLE),
    ("journey_unknown.json", RiskLevel.UNKNOWN),
])
def test_dashboard_fixture(filename, expected_risk):
    result = JourneyResponse.model_validate(
        load_fixture(filename)
    )

    assert result.assessment.risk_level == expected_risk
    assert result.data_mode == DataMode.REPLAY
    assert len(result.legs) == 2
    assert result.assessment.miss_probability is None


@pytest.mark.parametrize("filename,available,buffer", [
    ("journey_normal.json", 1500, 840),
    ("journey_high_risk.json", 720, 60),
    ("journey_infeasible.json", 180, -480),
])
def test_fixture_timing_consistency(filename, available, buffer):
    journey = JourneyResponse.model_validate(
        load_fixture(filename)
    )

    assessment = journey.assessment

    assert assessment.available_seconds == available
    assert assessment.buffer_seconds == buffer

    actual_available = (
        assessment.outbound_departure - assessment.inbound_arrival
    ).total_seconds()

    assert actual_available == available
    assert available - assessment.transfer.estimate_seconds == buffer

    inbound = journey.legs[0].interchange_snapshot
    outbound = journey.legs[1].interchange_snapshot

    assert inbound.expected_arrival == assessment.inbound_arrival
    assert outbound.expected_departure == assessment.outbound_departure


def test_unknown_fixture_does_not_invent_values():
    journey = JourneyResponse.model_validate(
        load_fixture("journey_unknown.json")
    )

    assert journey.assessment.available_seconds is None
    assert journey.assessment.buffer_seconds is None
    assert journey.assessment.transfer.estimate_seconds is None


@pytest.mark.parametrize("filename", [
    "journey_normal.json",
    "journey_high_risk.json",
    "journey_infeasible.json",
    "journey_unknown.json",
])
def test_dashboard_json_round_trip(filename):
    original = JourneyResponse.model_validate(
        load_fixture(filename)
    )

    restored = JourneyResponse.model_validate_json(
        original.model_dump_json()
    )

    assert restored == original


def test_rejects_snapshot_from_different_train():
    payload = load_fixture("journey_high_risk.json")
    payload["legs"][0]["interchange_snapshot"]["train_number"] = "99999"

    with pytest.raises(ValidationError, match="different train run"):
        JourneyResponse.model_validate(payload)


def test_rejects_snapshot_from_wrong_run_date():
    payload = load_fixture("journey_high_risk.json")
    payload["legs"][0]["interchange_snapshot"]["origin_start_date"] = "2026-12-16"

    with pytest.raises(ValidationError, match="different train run"):
        JourneyResponse.model_validate(payload)


def test_rejects_incorrect_connection_station():
    payload = load_fixture("journey_high_risk.json")
    payload["connection_station"] = "TNA"

    with pytest.raises(ValidationError, match="connection station"):
        JourneyResponse.model_validate(payload)


def test_rejects_incorrect_snapshot_station():
    payload = load_fixture("journey_high_risk.json")
    payload["legs"][0]["interchange_snapshot"]["station_code"] = "TNA"

    with pytest.raises(ValidationError, match="Snapshot station"):
        JourneyResponse.model_validate(payload)


def test_rejects_invalid_schedule():
    payload = load_fixture("journey_high_risk.json")
    payload["legs"][0]["scheduled_arrival"] = "2026-12-16T04:30:00Z"

    with pytest.raises(ValidationError, match="precedes departure"):
        JourneyResponse.model_validate(payload)


def test_rejects_invalid_journey_update_time():
    payload = load_fixture("journey_high_risk.json")
    payload["updated_at"] = "2026-12-16T04:30:00Z"

    with pytest.raises(ValidationError, match="precedes creation"):
        JourneyResponse.model_validate(payload)


def test_accepts_unavailable_snapshot():
    payload = load_fixture("journey_unknown.json")
    payload["legs"][0]["interchange_snapshot"] = None

    result = JourneyResponse.model_validate(payload)

    assert result.legs[0].interchange_snapshot is None
