from datetime import UTC, date, datetime, timedelta

import pytest

from backend.models.railway import (
    DataProvenance,
    Freshness,
    TrainRunIdentity,
    TrainStatus,
)
from backend.railway.client import (
    RailwayErrorCode,
    RailwayProviderError,
)
from backend.railway.normalizer import (
    calculate_freshness,
    normalize_live_snapshot,
    parse_timestamp,
)

FETCHED_AT = datetime(2026, 12, 18, 4, 45, tzinfo=UTC)

RUN = TrainRunIdentity(
    train_number="12919",
    origin_start_date=date(2026, 12, 17),
)


@pytest.fixture
def provider_payload():
    return {
        "trainNumber": "12919",
        "startDate": "2026-12-17",
        "status": "running",
        "isLive": True,
        "lastUpdatedAt": "2026-12-18T10:14:00+05:30",
        "route": [
            {
                "stationCode": "KYN",
                "sequence": 8,
                "isHalt": True,
                "status": "upcoming",
                "provenance": "predicted",
                "scheduledArrival": "2026-12-18T10:00:00+05:30",
                "scheduledDeparture": "2026-12-18T10:05:00+05:30",
                "actualArrival": "2026-12-18T10:33:00+05:30",
                "actualDeparture": "2026-12-18T10:38:00+05:30",
                "delayArrival": 33,
                "delayDeparture": 33,
                "platform": "2",
            }
        ],
    }


def normalize(payload, **kwargs):
    return normalize_live_snapshot(
        payload=payload,
        requested_run=RUN,
        station_code="KYN",
        fetched_at=FETCHED_AT,
        **kwargs,
    )


def test_valid_snapshot(provider_payload):
    result = normalize(provider_payload)

    assert result.train_number == "12919"
    assert result.origin_start_date == date(2026, 12, 17)
    assert result.station_code == "KYN"
    assert result.stop_sequence == 8
    assert result.status == TrainStatus.RUNNING
    assert result.source == "RAILRADAR"


def test_predicted_actual_fields_are_not_observations(provider_payload):
    result = normalize(provider_payload)

    assert result.actual_arrival is None
    assert result.actual_departure is None

    assert result.expected_arrival == datetime(
        2026, 12, 18, 5, 3, tzinfo=UTC
    )
    assert result.expected_departure == datetime(
        2026, 12, 18, 5, 8, tzinfo=UTC
    )
    assert result.timing_provenance == DataProvenance.PREDICTED


def test_observed_departure(provider_payload):
    stop = provider_payload["route"][0]
    stop.update({
        "provenance": "observed",
        "status": "departed",
        "actualArrival": "2026-12-18T10:10:00+05:30",
        "actualDeparture": "2026-12-18T10:12:00+05:30",
    })

    result = normalize(provider_payload)

    assert result.actual_arrival is not None
    assert result.actual_departure is not None
    assert result.status == TrainStatus.DEPARTED
    assert result.timing_provenance == DataProvenance.OBSERVED


def test_observed_arrival_without_departure(provider_payload):
    stop = provider_payload["route"][0]
    stop.update({
        "provenance": "observed",
        "status": "at-station",
        "actualArrival": "2026-12-18T10:12:00+05:30",
    })

    result = normalize(provider_payload)

    assert result.actual_arrival is not None
    assert result.actual_departure is None
    assert result.status == TrainStatus.ARRIVED


def test_future_actual_timestamps_are_not_observed(provider_payload):
    stop = provider_payload["route"][0]
    stop["provenance"] = "observed"
    stop["status"] = "departed"

    result = normalize(provider_payload)

    assert result.actual_arrival is None
    assert result.actual_departure is None
    assert result.status == TrainStatus.UNKNOWN


def test_explicit_expected_timestamp_takes_priority(provider_payload):
    provider_payload["route"][0]["expectedArrival"] = (
        "2026-12-18T10:40:00+05:30"
    )

    result = normalize(provider_payload)

    assert result.expected_arrival == datetime(
        2026, 12, 18, 5, 10, tzinfo=UTC
    )


@pytest.mark.parametrize("delay", [33, 0, -5])
def test_station_specific_delay_fallback(provider_payload, delay):
    stop = provider_payload["route"][0]
    stop.pop("actualArrival")
    stop["delayArrival"] = delay

    result = normalize(provider_payload)

    assert result.expected_arrival == (
        result.scheduled_arrival + timedelta(minutes=delay)
    )


@pytest.mark.parametrize("delay", [
    None,
    "33",
    True,
    float("inf"),
    float("nan"),
])
def test_invalid_or_missing_delay(provider_payload, delay):
    stop = provider_payload["route"][0]
    stop.pop("actualArrival")
    stop["delayArrival"] = delay

    result = normalize(provider_payload)

    assert result.expected_arrival is None


def test_scheduled_only_data(provider_payload):
    stop = provider_payload["route"][0]

    for field in [
        "actualArrival",
        "actualDeparture",
        "delayArrival",
        "delayDeparture",
        "provenance",
    ]:
        stop.pop(field)

    result = normalize(provider_payload)

    assert result.expected_arrival is None
    assert result.expected_departure is None
    assert result.timing_provenance == DataProvenance.SCHEDULED


def test_completely_missing_timing_data(provider_payload):
    provider_payload["route"][0] = {
        "stationCode": "KYN",
        "sequence": 8,
        "isHalt": True,
    }

    result = normalize(provider_payload)

    assert result.timing_provenance == DataProvenance.UNKNOWN
    assert result.status == TrainStatus.UNKNOWN
    assert result.expected_arrival is None


@pytest.mark.parametrize("field,value", [
    ("trainNumber", "99999"),
    ("startDate", "2026-12-18"),
    ("startDate", None),
])
def test_rejects_wrong_train_run(provider_payload, field, value):
    provider_payload[field] = value

    with pytest.raises(RailwayProviderError) as exc:
        normalize(provider_payload)

    assert exc.value.code == RailwayErrorCode.INVALID_RESPONSE


@pytest.mark.parametrize("route", [None, {}, "invalid"])
def test_rejects_invalid_route(provider_payload, route):
    provider_payload["route"] = route

    with pytest.raises(RailwayProviderError) as exc:
        normalize(provider_payload)

    assert exc.value.code == RailwayErrorCode.INVALID_RESPONSE


def test_rejects_station_not_on_route(provider_payload):
    provider_payload["route"][0]["stationCode"] = "TNA"

    with pytest.raises(RailwayProviderError) as exc:
        normalize(provider_payload)

    assert exc.value.code == RailwayErrorCode.NOT_FOUND


def test_rejects_non_halting_station(provider_payload):
    provider_payload["route"][0]["isHalt"] = False

    with pytest.raises(RailwayProviderError) as exc:
        normalize(provider_payload)

    assert exc.value.code == RailwayErrorCode.NOT_FOUND


def test_requires_sequence_for_repeated_station(provider_payload):
    second_stop = provider_payload["route"][0].copy()
    second_stop["sequence"] = 20
    provider_payload["route"].append(second_stop)

    with pytest.raises(RailwayProviderError, match="Ambiguous"):
        normalize(provider_payload)


def test_selects_correct_repeated_station(provider_payload):
    second_stop = provider_payload["route"][0].copy()
    second_stop["sequence"] = 20
    second_stop["platform"] = "7"
    provider_payload["route"].append(second_stop)

    result = normalize(provider_payload, stop_sequence=20)

    assert result.stop_sequence == 20
    assert result.platform == "7"


def test_rejects_wrong_stop_sequence(provider_payload):
    with pytest.raises(RailwayProviderError) as exc:
        normalize(provider_payload, stop_sequence=99)

    assert exc.value.code == RailwayErrorCode.NOT_FOUND


def test_ignores_non_object_route_entries(provider_payload):
    provider_payload["route"].insert(0, None)

    result = normalize(provider_payload)

    assert result.station_code == "KYN"


@pytest.mark.parametrize("platform", [None, "", " ", 2])
def test_unknown_platform(provider_payload, platform):
    provider_payload["route"][0]["platform"] = platform

    result = normalize(provider_payload)

    assert result.platform is None
    assert result.platform_provenance == DataProvenance.UNKNOWN


def test_platform_is_not_automatically_confirmed(provider_payload):
    result = normalize(provider_payload)

    assert result.platform == "2"
    assert result.platform_provenance == DataProvenance.UNKNOWN


def test_provider_cancelled_train(provider_payload):
    provider_payload["status"] = "cancelled"

    result = normalize(provider_payload)

    assert result.status == TrainStatus.CANCELLED


def test_cancelled_stop(provider_payload):
    provider_payload["route"][0]["status"] = "cancelled"

    result = normalize(provider_payload)

    assert result.status == TrainStatus.CANCELLED


def test_scheduled_train_not_running(provider_payload):
    provider_payload["status"] = "not-started"

    result = normalize(provider_payload)

    assert result.status == TrainStatus.SCHEDULED


def test_fresh_prediction(provider_payload):
    result = normalize(provider_payload)

    assert result.freshness == Freshness.FRESH
    assert result.source_updated_at == datetime(
        2026, 12, 18, 4, 44, tzinfo=UTC
    )


def test_stale_prediction(provider_payload):
    provider_payload["lastUpdatedAt"] = "2026-12-18T04:00:00Z"

    result = normalize(provider_payload)

    assert result.freshness == Freshness.STALE


def test_station_update_takes_priority(provider_payload):
    provider_payload["route"][0]["lastUpdatedAt"] = (
        "2026-12-18T04:30:00Z"
    )

    result = normalize(provider_payload)

    assert result.freshness == Freshness.STALE


def test_non_live_prediction_has_unknown_freshness(provider_payload):
    provider_payload["isLive"] = False

    result = normalize(provider_payload)

    assert result.freshness == Freshness.UNKNOWN
    assert result.source_updated_at is None


def test_missing_update_timestamp(provider_payload):
    provider_payload.pop("lastUpdatedAt")

    result = normalize(provider_payload)

    assert result.freshness == Freshness.UNKNOWN


def test_custom_freshness_threshold(provider_payload):
    result = normalize(provider_payload, max_age_seconds=30)

    assert result.freshness == Freshness.STALE


@pytest.mark.parametrize("age,expected", [
    (-1, Freshness.UNKNOWN),
    (0, Freshness.FRESH),
    (299, Freshness.FRESH),
    (300, Freshness.FRESH),
    (301, Freshness.STALE),
])
def test_freshness_boundaries(age, expected):
    updated_at = FETCHED_AT - timedelta(seconds=age)

    assert calculate_freshness(updated_at, FETCHED_AT) == expected


@pytest.mark.parametrize("value", [
    None,
    12345,
    "",
    "invalid",
    "2026-12-18T10:33:00",
])
def test_invalid_timestamps_are_unknown(value):
    assert parse_timestamp(value) is None


def test_rejects_naive_fetch_timestamp(provider_payload):
    with pytest.raises(ValueError, match="timezone-aware"):
        normalize_live_snapshot(
            payload=provider_payload,
            requested_run=RUN,
            station_code="KYN",
            fetched_at=datetime(2026, 12, 18, 4, 45),
        )


def test_invalid_snapshot_schema_is_sanitized(provider_payload):
    provider_payload["route"][0]["sequence"] = -1

    with pytest.raises(RailwayProviderError) as exc:
        normalize(provider_payload)

    assert exc.value.code == RailwayErrorCode.INVALID_RESPONSE


def test_normalized_snapshot_json_round_trip(provider_payload):
    from backend.models.railway import TrainSnapshot

    original = normalize(provider_payload)

    restored = TrainSnapshot.model_validate_json(
        original.model_dump_json()
    )

    assert original == restored


@pytest.mark.parametrize(
    ("payload", "expected_message"),
    [
        ({"trainNumber": "12919", "startDate": "2026-12-17"}, "Invalid train route."),
        ({"trainNumber": "12919", "startDate": "2026-12-17", "route": []}, "No usable train observations."),
        (
            {
                "trainNumber": "12919",
                "startDate": "2026-12-18",
                "route": [{"stationCode": "KYN", "sequence": 8, "isHalt": True}],
            },
            "No usable train observations.",
        ),
    ],
)
def test_normalize_train_run_rejects_unusable_payloads(payload, expected_message) -> None:
    from datetime import UTC, date, datetime

    from backend.railway.normalizer import TrainRunIdentity
    from backend.services.railway_refresh import normalize_train_run

    run = TrainRunIdentity(train_number="12919", origin_start_date=date(2026, 12, 17))
    fetched_at = datetime(2026, 12, 18, 8, 32, 47, tzinfo=UTC)

    with pytest.raises(RailwayProviderError) as exc:
        normalize_train_run(payload, run, fetched_at)

    assert exc.value.code == RailwayErrorCode.INVALID_RESPONSE
    assert str(exc.value) == expected_message
