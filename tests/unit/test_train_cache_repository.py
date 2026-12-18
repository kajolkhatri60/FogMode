from datetime import UTC, date, datetime

import boto3
import pytest
from moto import mock_aws

from backend.models.railway import (
    TrainRunIdentity,
    TrainSnapshot,
)
from backend.repositories.train_cache import (
    DynamoTrainCacheRepository,
    live_run_key,
    stop_key,
)

NOW = int(
    datetime(2026, 12, 18, 4, 45, tzinfo=UTC).timestamp()
)

RUN = TrainRunIdentity(
    train_number="12919",
    origin_start_date=date(2026, 12, 17),
)


@pytest.fixture
def table():
    with mock_aws():
        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-southeast-2",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )

        yield dynamodb.create_table(
            TableName="fogmode-train-cache-test",
            KeySchema=[
                {
                    "AttributeName": "run_key",
                    "KeyType": "HASH",
                },
            ],
            AttributeDefinitions=[
                {
                    "AttributeName": "run_key",
                    "AttributeType": "S",
                },
            ],
            BillingMode="PAY_PER_REQUEST",
        )


@pytest.fixture
def repository(table):
    return DynamoTrainCacheRepository(table)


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
        "source_updated_at": "2026-12-18T04:44:00Z",
        "fetched_at": "2026-12-18T04:45:00Z",
        "freshness": "FRESH",
    }

    data.update(changes)

    return TrainSnapshot.model_validate(data)


def seed_cache(repository):
    lease = repository.claim(RUN, NOW)

    assert lease is not None

    snapshot = make_snapshot()

    assert repository.complete(
        lease,
        (snapshot,),
        NOW + 5,
        NOW + 300,
        NOW + 3600,
    )

    return snapshot


def test_live_run_key():
    assert live_run_key(RUN) == "LIVE#12919#2026-12-17"


def test_station_key():
    assert stop_key(make_snapshot()) == "KYN#8"


def test_unknown_station_sequence():
    snapshot = make_snapshot(stop_sequence=None)

    assert stop_key(snapshot) == "KYN#UNKNOWN"


def test_cache_miss(repository):
    assert repository.get(RUN, NOW) is None


def test_first_refresh_claim(repository):
    lease = repository.claim(RUN, NOW)

    assert lease is not None
    assert lease.revision == 0
    assert lease.previous.snapshots == ()
    assert lease.expires_at_epoch == NOW + 45


def test_duplicate_refresh_claim(repository):
    assert repository.claim(RUN, NOW) is not None

    assert repository.claim(RUN, NOW + 1) is None


def test_two_workers_share_refresh_lease(table):
    first_worker = DynamoTrainCacheRepository(table)
    second_worker = DynamoTrainCacheRepository(table)

    assert first_worker.claim(RUN, NOW) is not None
    assert second_worker.claim(RUN, NOW + 1) is None


def test_expired_lease_can_be_reclaimed(repository):
    first = repository.claim(RUN, NOW)

    second = repository.claim(RUN, NOW + 45)

    assert first is not None
    assert second is not None
    assert first.lease_id != second.lease_id


def test_snapshot_round_trip(repository):
    snapshot = seed_cache(repository)

    cached = repository.get(RUN, NOW + 10)

    assert cached is not None
    assert cached.revision == 1
    assert cached.snapshots == (snapshot,)
    assert cached.refresh_after_epoch == NOW + 300
    assert cached.last_error_code is None


def test_station_sequence_survives_dynamodb(repository):
    seed_cache(repository)

    cached = repository.get(RUN, NOW + 10)

    assert cached.snapshots[0].stop_sequence == 8
    assert type(cached.snapshots[0].stop_sequence) is int


def test_refresh_not_due(repository):
    seed_cache(repository)

    assert repository.claim(RUN, NOW + 299) is None


def test_refresh_due(repository):
    seed_cache(repository)

    lease = repository.claim(RUN, NOW + 300)

    assert lease is not None
    assert lease.revision == 1
    assert len(lease.previous.snapshots) == 1


def test_old_worker_cannot_overwrite_new_worker(repository):
    old = repository.claim(RUN, NOW)
    new = repository.claim(RUN, NOW + 45)

    assert old is not None
    assert new is not None

    assert repository.complete(
        new,
        (make_snapshot(platform="7"),),
        NOW + 46,
        NOW + 300,
        NOW + 3600,
    )

    assert not repository.complete(
        old,
        (make_snapshot(platform="2"),),
        NOW + 47,
        NOW + 300,
        NOW + 3600,
    )

    cached = repository.get(RUN, NOW + 48)

    assert cached.snapshots[0].platform == "7"
    assert cached.revision == 1


def test_expired_worker_cannot_commit(repository):
    lease = repository.claim(RUN, NOW)

    assert not repository.complete(
        lease,
        (make_snapshot(),),
        NOW + 45,
        NOW + 300,
        NOW + 3600,
    )


def test_failed_refresh_preserves_last_observations(repository):
    original = seed_cache(repository)

    lease = repository.claim(RUN, NOW + 300)

    assert repository.fail(
        lease,
        "PROVIDER_UNAVAILABLE",
        NOW + 305,
        NOW + 600,
    )

    cached = repository.get(RUN, NOW + 306)

    assert cached.snapshots == (original,)
    assert cached.revision == 1
    assert cached.last_error_code == "PROVIDER_UNAVAILABLE"
    assert cached.refresh_after_epoch == NOW + 600

    assert cached.last_success_at == datetime.fromtimestamp(
        NOW + 5, tz=UTC
    )


def test_failed_refresh_enforces_backoff(repository):
    seed_cache(repository)

    lease = repository.claim(RUN, NOW + 300)

    assert repository.fail(
        lease,
        "RATE_LIMITED",
        NOW + 301,
        NOW + 600,
    )

    assert repository.claim(RUN, NOW + 599) is None
    assert repository.claim(RUN, NOW + 600) is not None


def test_stale_worker_cannot_record_failure(repository):
    first = repository.claim(RUN, NOW)

    assert repository.claim(RUN, NOW + 45) is not None

    assert not repository.fail(
        first,
        "PROVIDER_UNAVAILABLE",
        NOW + 46,
        NOW + 300,
    )


def test_successful_retry_clears_error(repository):
    first = repository.claim(RUN, NOW)

    assert repository.fail(
        first,
        "RATE_LIMITED",
        NOW + 1,
        NOW + 60,
    )

    second = repository.claim(RUN, NOW + 60)

    assert repository.complete(
        second,
        (make_snapshot(),),
        NOW + 61,
        NOW + 300,
        NOW + 3600,
    )

    cached = repository.get(RUN, NOW + 62)

    assert cached.last_error_code is None


def test_expired_cache_not_returned(repository):
    seed_cache(repository)

    assert repository.get(RUN, NOW + 3600) is None


def test_expired_cache_not_reused_during_claim(repository):
    seed_cache(repository)

    lease = repository.claim(RUN, NOW + 3600)

    assert lease is not None
    assert lease.previous.snapshots == ()


def test_different_train_run_date_isolated(repository):
    seed_cache(repository)

    another_run = TrainRunIdentity(
        train_number="12919",
        origin_start_date=date(2026, 12, 18),
    )

    assert repository.get(another_run, NOW + 10) is None
    assert repository.claim(another_run, NOW + 10) is not None


def test_wrong_train_snapshot_rejected(repository):
    lease = repository.claim(RUN, NOW)

    snapshot = make_snapshot(train_number="12101")

    with pytest.raises(ValueError, match="another train"):
        repository.complete(
            lease,
            (snapshot,),
            NOW + 1,
            NOW + 300,
            NOW + 3600,
        )


def test_duplicate_station_observations_rejected(repository):
    lease = repository.claim(RUN, NOW)
    snapshot = make_snapshot()

    with pytest.raises(ValueError, match="Duplicate"):
        repository.complete(
            lease,
            (snapshot, snapshot),
            NOW + 1,
            NOW + 300,
            NOW + 3600,
        )


def test_empty_observations_rejected(repository):
    lease = repository.claim(RUN, NOW)

    with pytest.raises(ValueError, match="empty"):
        repository.complete(
            lease,
            (),
            NOW + 1,
            NOW + 300,
            NOW + 3600,
        )


def test_oversized_cache_rejected(repository, monkeypatch):
    monkeypatch.setattr(
        "backend.repositories.train_cache.MAX_STOPS_BYTES",
        10,
    )

    lease = repository.claim(RUN, NOW)

    with pytest.raises(ValueError, match="size limit"):
        repository.complete(
            lease,
            (make_snapshot(),),
            NOW + 1,
            NOW + 300,
            NOW + 3600,
        )


def test_invalid_lease_duration(repository):
    with pytest.raises(ValueError, match="positive"):
        repository.claim(RUN, NOW, lease_seconds=0)


def test_invalid_refresh_deadline(repository):
    lease = repository.claim(RUN, NOW)

    with pytest.raises(ValueError, match="past"):
        repository.complete(
            lease,
            (make_snapshot(),),
            NOW + 10,
            NOW + 5,
            NOW + 3600,
        )


def test_invalid_retention_deadline(repository):
    lease = repository.claim(RUN, NOW)

    with pytest.raises(ValueError, match="retention"):
        repository.complete(
            lease,
            (make_snapshot(),),
            NOW + 1,
            NOW + 300,
            NOW + 200,
        )


def test_invalid_retry_deadline(repository):
    lease = repository.claim(RUN, NOW)

    with pytest.raises(ValueError, match="future"):
        repository.fail(
            lease,
            "RATE_LIMITED",
            NOW + 10,
            NOW + 10,
        )


def test_decimal_fractional_sequence_rejected():
    from decimal import Decimal

    from backend.repositories.train_cache import _decode_snapshot

    snapshot = make_snapshot().model_dump(mode="json")
    snapshot["stop_sequence"] = Decimal("8.5")

    with pytest.raises(ValueError, match="Invalid stored"):
        _decode_snapshot(snapshot)


def test_unknown_sequence_survives_round_trip(repository):
    lease = repository.claim(RUN, NOW)
    snapshot = make_snapshot(stop_sequence=None)

    assert repository.complete(
        lease,
        (snapshot,),
        NOW + 1,
        NOW + 300,
        NOW + 3600,
    )

    cached = repository.get(RUN, NOW + 2)

    assert cached.snapshots[0].stop_sequence is None


@pytest.mark.parametrize("operation", ["claim", "complete", "fail"])
def test_unexpected_database_error(repository, monkeypatch, operation):
    from unittest.mock import Mock

    from botocore.exceptions import ClientError

    lease = repository.claim(RUN, NOW)

    update = Mock(
        side_effect=ClientError(
            {
                "Error": {
                    "Code": "AccessDeniedException",
                    "Message": "Access denied",
                }
            },
            "UpdateItem",
        )
    )

    monkeypatch.setattr(repository.table, "update_item", update)

    with pytest.raises(ClientError):
        if operation == "claim":
            repository.claim(RUN, NOW + 60)
        elif operation == "complete":
            repository.complete(
                lease,
                (make_snapshot(),),
                NOW + 1,
                NOW + 300,
                NOW + 3600,
            )
        else:
            repository.fail(
                lease,
                "PROVIDER_UNAVAILABLE",
                NOW + 1,
                NOW + 60,
            )
