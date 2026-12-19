from datetime import UTC, datetime, timedelta

import pytest

from backend.models.railway import (
    DataProvenance,
    Freshness,
    TrainSnapshot,
)
from backend.railway.reconciliation import (
    choose_observation,
    merge_observations,
    reassess_freshness,
)

NOW = datetime(2026, 12, 18, 4, 45, tzinfo=UTC)


def make_snapshot(**changes):
    data = {
        "train_number": "12919",
        "origin_start_date": "2026-12-17",
        "station_code": "KYN",
        "stop_sequence": 8,
        "scheduled_arrival": "2026-12-18T04:30:00Z",
        "scheduled_departure": "2026-12-18T04:35:00Z",
        "expected_arrival": "2026-12-18T05:03:00Z",
        "expected_departure": "2026-12-18T05:08:00Z",
        "actual_arrival": None,
        "actual_departure": None,
        "platform": "2",
        "status": "RUNNING",
        "timing_provenance": "PREDICTED",
        "platform_provenance": "UNKNOWN",
        "source": "RAILRADAR",
        "source_updated_at": NOW - timedelta(minutes=1),
        "fetched_at": NOW,
        "freshness": "FRESH",
    }

    data.update(changes)

    return TrainSnapshot.model_validate(data)


def test_newer_observation_replaces_previous():
    previous = make_snapshot()

    incoming = make_snapshot(
        platform="7",
        source_updated_at=NOW,
        fetched_at=NOW + timedelta(minutes=1),
    )

    assert choose_observation(previous, incoming) == incoming


def test_older_source_update_is_rejected():
    previous = make_snapshot()

    incoming = make_snapshot(
        platform="7",
        source_updated_at=NOW - timedelta(minutes=5),
        fetched_at=NOW + timedelta(minutes=1),
    )

    assert choose_observation(previous, incoming) == previous


def test_missing_source_timestamp_preserves_previous():
    previous = make_snapshot()

    incoming = make_snapshot(
        source_updated_at=None,
        fetched_at=NOW + timedelta(minutes=1),
    )

    assert choose_observation(previous, incoming) == previous


def test_observed_timing_not_replaced_by_prediction():
    previous = make_snapshot(
        timing_provenance=DataProvenance.OBSERVED,
        actual_arrival="2026-12-18T04:40:00Z",
        status="ARRIVED",
    )

    incoming = make_snapshot(
        source_updated_at=NOW,
        fetched_at=NOW + timedelta(minutes=1),
    )

    assert choose_observation(previous, incoming) == previous


def test_older_fetch_timestamp_is_rejected():
    previous = make_snapshot()

    incoming = make_snapshot(
        fetched_at=NOW - timedelta(seconds=10),
    )

    assert choose_observation(previous, incoming) == previous


def test_different_train_cannot_be_reconciled():
    previous = make_snapshot()
    incoming = make_snapshot(train_number="12101")

    with pytest.raises(ValueError, match="different train"):
        choose_observation(previous, incoming)


def test_different_station_cannot_be_reconciled():
    previous = make_snapshot()
    incoming = make_snapshot(station_code="TNA")

    with pytest.raises(ValueError, match="different train"):
        choose_observation(previous, incoming)


def test_missing_stop_preserved_during_merge():
    first = make_snapshot()

    second = make_snapshot(
        station_code="TNA",
        stop_sequence=9,
    )

    merged = merge_observations((first,), (second,))

    assert merged == (first, second)


def test_merge_updates_existing_stop():
    previous = make_snapshot()

    incoming = make_snapshot(
        platform="9",
        source_updated_at=NOW,
        fetched_at=NOW + timedelta(minutes=1),
    )

    assert merge_observations(
        (previous,), (incoming,)
    ) == (incoming,)


def test_identical_observation_is_stable():
    snapshot = make_snapshot()

    assert choose_observation(snapshot, snapshot) == snapshot


@pytest.mark.parametrize(
    ("age_seconds", "expected"),
    [
        (0, Freshness.FRESH),
        (60, Freshness.FRESH),
        (300, Freshness.FRESH),
        (301, Freshness.STALE),
        (3600, Freshness.STALE),
        (-1, Freshness.UNKNOWN),
    ],
)
def test_freshness_recalculation(age_seconds, expected):
    snapshot = make_snapshot()

    now = snapshot.source_updated_at + timedelta(
        seconds=age_seconds
    )

    result = reassess_freshness(snapshot, now)

    assert result.freshness == expected


def test_missing_timestamp_means_unknown_freshness():
    snapshot = make_snapshot(source_updated_at=None)

    result = reassess_freshness(snapshot, NOW)

    assert result.freshness == Freshness.UNKNOWN


def test_freshness_does_not_modify_original_timestamp():
    snapshot = make_snapshot()

    result = reassess_freshness(
        snapshot,
        NOW + timedelta(hours=1),
    )

    assert result.source_updated_at == snapshot.source_updated_at
    assert result.fetched_at == snapshot.fetched_at


def test_invalid_freshness_threshold():
    with pytest.raises(ValueError):
        reassess_freshness(
            make_snapshot(),
            NOW,
            max_age_seconds=0,
        )


def test_naive_assessment_time_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        reassess_freshness(
            make_snapshot(),
            NOW.replace(tzinfo=None),
        )
