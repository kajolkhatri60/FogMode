from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from backend.models.railway import (
    DataProvenance,
    Freshness,
    TrainRunIdentity,
    TrainSnapshot,
    TrainStatus,
)


@pytest.fixture
def snapshot_payload():
    return {
        "train_number": "12919",
        "origin_start_date": "2026-12-17",
        "station_code": "KYN",
        "source": "SCENARIO_FIXTURE",
    }


def test_valid_train_snapshot(snapshot_payload):
    snapshot = TrainSnapshot(**snapshot_payload)

    assert snapshot.train_number == "12919"
    assert snapshot.station_code == "KYN"
    assert snapshot.origin_start_date == date(2026, 12, 17)


def test_preserves_leading_zeros(snapshot_payload):
    snapshot_payload["train_number"] = "00107"

    snapshot = TrainSnapshot(**snapshot_payload)

    assert snapshot.train_number == "00107"


def test_different_start_dates_identify_different_runs():
    first = TrainRunIdentity(
        train_number="12919",
        origin_start_date="2026-12-17",
    )
    second = TrainRunIdentity(
        train_number="12919",
        origin_start_date="2026-12-18",
    )

    assert first != second


def test_missing_data_remains_unknown(snapshot_payload):
    snapshot = TrainSnapshot(**snapshot_payload)

    assert snapshot.platform is None
    assert snapshot.expected_arrival is None
    assert snapshot.actual_arrival is None
    assert snapshot.source_updated_at is None
    assert snapshot.freshness == Freshness.UNKNOWN
    assert snapshot.status == TrainStatus.UNKNOWN


def test_predicted_arrival_is_not_actual_arrival(snapshot_payload):
    snapshot_payload["expected_arrival"] = "2026-12-18T10:33:00+05:30"
    snapshot_payload["timing_provenance"] = "PREDICTED"

    snapshot = TrainSnapshot(**snapshot_payload)

    assert snapshot.expected_arrival is not None
    assert snapshot.actual_arrival is None
    assert snapshot.timing_provenance == DataProvenance.PREDICTED


def test_ist_timestamp_converts_to_utc(snapshot_payload):
    snapshot_payload["expected_arrival"] = "2026-12-18T10:33:00+05:30"

    snapshot = TrainSnapshot(**snapshot_payload)

    assert snapshot.expected_arrival == datetime(
        2026, 12, 18, 5, 3, tzinfo=UTC
    )


def test_overnight_journey_preserves_dates(snapshot_payload):
    snapshot_payload["scheduled_arrival"] = "2026-12-18T00:15:00+05:30"

    snapshot = TrainSnapshot(**snapshot_payload)

    assert snapshot.origin_start_date == date(2026, 12, 17)
    assert snapshot.scheduled_arrival == datetime(
        2026, 12, 17, 18, 45, tzinfo=UTC
    )


def test_rejects_timezone_naive_timestamp(snapshot_payload):
    snapshot_payload["expected_arrival"] = "2026-12-18T10:33:00"

    with pytest.raises(ValidationError):
        TrainSnapshot(**snapshot_payload)


@pytest.mark.parametrize("train_number", [
    "",
    "ABC123",
    12919,
    "-123",
    "12919.0",
])
def test_rejects_invalid_train_numbers(snapshot_payload, train_number):
    snapshot_payload["train_number"] = train_number

    with pytest.raises(ValidationError):
        TrainSnapshot(**snapshot_payload)


@pytest.mark.parametrize("station_code", ["", "kyn", "KYN@"])
def test_rejects_invalid_station_codes(snapshot_payload, station_code):
    snapshot_payload["station_code"] = station_code

    with pytest.raises(ValidationError):
        TrainSnapshot(**snapshot_payload)


def test_rejects_negative_stop_sequence(snapshot_payload):
    snapshot_payload["stop_sequence"] = -1

    with pytest.raises(ValidationError):
        TrainSnapshot(**snapshot_payload)


def test_rejects_invalid_status(snapshot_payload):
    snapshot_payload["status"] = "INVALID"

    with pytest.raises(ValidationError):
        TrainSnapshot(**snapshot_payload)


def test_rejects_invalid_provenance(snapshot_payload):
    snapshot_payload["timing_provenance"] = "GUARANTEED"

    with pytest.raises(ValidationError):
        TrainSnapshot(**snapshot_payload)


def test_rejects_invalid_freshness(snapshot_payload):
    snapshot_payload["freshness"] = "PERFECT"

    with pytest.raises(ValidationError):
        TrainSnapshot(**snapshot_payload)


def test_rejects_unknown_fields(snapshot_payload):
    snapshot_payload["unexpected_field"] = "unexpected"

    with pytest.raises(ValidationError):
        TrainSnapshot(**snapshot_payload)


def test_accepts_platform_change(snapshot_payload):
    previous = TrainSnapshot(**snapshot_payload, platform="2")
    updated = TrainSnapshot(**snapshot_payload, platform="7")

    assert previous.platform != updated.platform


def test_json_serialization_preserves_missing_values(snapshot_payload):
    snapshot = TrainSnapshot(**snapshot_payload)

    result = snapshot.model_dump(mode="json")

    assert result["platform"] is None
    assert result["expected_arrival"] is None
    assert result["origin_start_date"] == "2026-12-17"
    assert result["freshness"] == "UNKNOWN"
