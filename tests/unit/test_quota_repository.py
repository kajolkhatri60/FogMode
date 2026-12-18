from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from backend.repositories.quota import (
    DynamoQuotaRepository,
    QuotaPolicy,
)

TABLE_NAME = "fogmode-activity-test"

START = datetime(2026, 12, 18, tzinfo=UTC)
END = START + timedelta(days=30)


@pytest.fixture
def dynamodb():
    with mock_aws():
        client = boto3.client(
            "dynamodb",
            region_name="ap-southeast-2",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )

        client.create_table(
            TableName=TABLE_NAME,
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )

        yield client


def make_repository(
    client,
    period_limit=500,
    minute_limit=30,
    minimum_gap_ms=2100,
):
    policy = QuotaPolicy(
        period_start=START,
        period_end=END,
        period_limit=period_limit,
        minute_limit=minute_limit,
        minimum_gap_ms=minimum_gap_ms,
    )

    return DynamoQuotaRepository(
        client,
        TABLE_NAME,
        policy,
    )


def read_item(client, sort_key):
    response = client.get_item(
        TableName=TABLE_NAME,
        Key={
            "PK": {"S": "QUOTA#railradar"},
            "SK": {"S": sort_key},
        },
        ConsistentRead=True,
    )

    return response.get("Item")


def period_key():
    return f"PERIOD#{int(START.timestamp())}#{int(END.timestamp())}"


def minute_key(now):
    minute_start = (int(now.timestamp()) // 60) * 60
    return f"MINUTE#{minute_start}"


def test_first_reservation(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.reserve(START) is True

    period = read_item(dynamodb, period_key())
    minute = read_item(dynamodb, minute_key(START))

    assert period["reserved_count"]["N"] == "1"
    assert minute["reserved_count"]["N"] == "1"


def test_shared_pacing_blocks_second_request(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.reserve(START) is True

    assert repository.reserve(
        START + timedelta(seconds=1)
    ) is False


def test_reservation_after_pacing_interval(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.reserve(START) is True

    assert repository.reserve(
        START + timedelta(milliseconds=2100)
    ) is True


def test_pacing_boundary(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.reserve(START) is True

    assert repository.reserve(
        START + timedelta(milliseconds=2099)
    ) is False

    assert repository.reserve(
        START + timedelta(milliseconds=2100)
    ) is True


def test_denied_request_does_not_increment_counters(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.reserve(START) is True

    assert repository.reserve(
        START + timedelta(seconds=1)
    ) is False

    period = read_item(dynamodb, period_key())
    minute = read_item(dynamodb, minute_key(START))

    assert period["reserved_count"]["N"] == "1"
    assert minute["reserved_count"]["N"] == "1"


def test_billing_period_quota_exhausted(dynamodb):
    repository = make_repository(
        dynamodb,
        period_limit=2,
    )

    assert repository.reserve(START) is True

    assert repository.reserve(
        START + timedelta(seconds=3)
    ) is True

    assert repository.reserve(
        START + timedelta(seconds=6)
    ) is False

    period = read_item(dynamodb, period_key())

    assert period["reserved_count"]["N"] == "2"


def test_minute_quota_exhausted(dynamodb):
    repository = make_repository(dynamodb)

    dynamodb.put_item(
        TableName=TABLE_NAME,
        Item={
            "PK": {"S": "QUOTA#railradar"},
            "SK": {"S": minute_key(START)},
            "reserved_count": {"N": "30"},
        },
    )

    assert repository.reserve(START) is False

    assert read_item(dynamodb, period_key()) is None
    assert read_item(dynamodb, "PACER") is None


def test_pacing_across_minute_boundary(dynamodb):
    repository = make_repository(dynamodb)

    first = START + timedelta(seconds=59)
    second = START + timedelta(seconds=60)
    third = START + timedelta(seconds=62)

    assert repository.reserve(first) is True
    assert repository.reserve(second) is False
    assert repository.reserve(third) is True

    assert read_item(
        dynamodb, minute_key(first)
    )["reserved_count"]["N"] == "1"

    assert read_item(
        dynamodb, minute_key(third)
    )["reserved_count"]["N"] == "1"


def test_separate_workers_share_quota(dynamodb):
    worker_one = make_repository(dynamodb)
    worker_two = make_repository(dynamodb)

    assert worker_one.reserve(START) is True
    assert worker_two.reserve(START) is False

    assert worker_two.reserve(
        START + timedelta(seconds=3)
    ) is True

    period = read_item(dynamodb, period_key())

    assert period["reserved_count"]["N"] == "2"


def test_expired_billing_window(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.reserve(END) is False

    assert read_item(dynamodb, period_key()) is None


def test_future_billing_window(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.reserve(
        START - timedelta(seconds=1)
    ) is False


def test_naive_reservation_timestamp(dynamodb):
    repository = make_repository(dynamodb)

    with pytest.raises(ValueError, match="timezone-aware"):
        repository.reserve(START.replace(tzinfo=None))


def test_period_counter_expiry(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.reserve(START) is True

    period = read_item(dynamodb, period_key())

    assert period["ttl_epoch"]["N"] == str(
        int(END.timestamp()) + 172800
    )


def test_lower_minute_limit_increases_pacing():
    policy = QuotaPolicy(
        period_start=START,
        period_end=END,
        minute_limit=10,
    )

    assert policy.effective_gap_ms == 6001


def test_default_pacing():
    policy = QuotaPolicy(
        period_start=START,
        period_end=END,
    )

    assert policy.effective_gap_ms == 2100


@pytest.mark.parametrize(
    "changes",
    [
        {"period_limit": 0},
        {"period_limit": 501},
        {"minute_limit": 0},
        {"minute_limit": 31},
        {"minimum_gap_ms": 2099},
        {"period_start": START.replace(tzinfo=None)},
        {"period_end": END.replace(tzinfo=None)},
        {"period_end": START},
        {"period_end": START - timedelta(days=1)},
    ],
)
def test_invalid_policy(changes):
    config = {
        "period_start": START,
        "period_end": END,
    }

    config.update(changes)

    with pytest.raises(ValueError):
        QuotaPolicy(**config)


def test_unexpected_database_error_is_propagated():
    client = Mock()

    client.transact_write_items.side_effect = ClientError(
        {
            "Error": {
                "Code": "AccessDeniedException",
                "Message": "Access denied",
            }
        },
        "TransactWriteItems",
    )

    repository = make_repository(client)

    with pytest.raises(ClientError):
        repository.reserve(START)


def test_transaction_conflict_denies_reservation():
    client = Mock()

    client.transact_write_items.side_effect = ClientError(
        {
            "Error": {
                "Code": "TransactionCanceledException",
                "Message": "Conflict",
            },
            "CancellationReasons": [
                {"Code": "None"},
                {"Code": "TransactionConflict"},
                {"Code": "None"},
            ],
        },
        "TransactWriteItems",
    )

    repository = make_repository(client)

    assert repository.reserve(START) is False


def test_unknown_transaction_error_is_propagated():
    client = Mock()

    client.transact_write_items.side_effect = ClientError(
        {
            "Error": {
                "Code": "TransactionCanceledException",
                "Message": "Invalid transaction",
            },
            "CancellationReasons": [
                {"Code": "ValidationError"},
            ],
        },
        "TransactWriteItems",
    )

    repository = make_repository(client)

    with pytest.raises(ClientError):
        repository.reserve(START)


def test_missing_cancellation_reasons_is_not_approval():
    client = Mock()

    client.transact_write_items.side_effect = ClientError(
        {
            "Error": {
                "Code": "TransactionCanceledException",
                "Message": "Unknown cancellation",
            }
        },
        "TransactWriteItems",
    )

    repository = make_repository(client)

    with pytest.raises(ClientError):
        repository.reserve(START)


def test_default_clock(dynamodb):
    now = datetime.now(UTC)

    policy = QuotaPolicy(
        period_start=now - timedelta(days=1),
        period_end=now + timedelta(days=1),
    )

    repository = DynamoQuotaRepository(
        dynamodb,
        TABLE_NAME,
        policy,
    )

    assert repository.reserve() is True


def test_global_cooldown_blocks_all_reservations(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.defer_until(
        START + timedelta(minutes=15)
    )

    assert repository.reserve(START) is False

    assert repository.reserve(
        START + timedelta(minutes=14)
    ) is False


def test_global_cooldown_expiry(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.defer_until(
        START + timedelta(minutes=15)
    )

    assert repository.reserve(
        START + timedelta(minutes=15)
    ) is True


def test_existing_cooldown_cannot_be_shortened(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.defer_until(
        START + timedelta(minutes=20)
    )

    assert repository.defer_until(
        START + timedelta(minutes=5)
    ) is False

    assert repository.reserve(
        START + timedelta(minutes=10)
    ) is False


def test_cooldown_can_be_extended(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.defer_until(
        START + timedelta(minutes=5)
    )

    assert repository.defer_until(
        START + timedelta(minutes=20)
    )

    assert repository.reserve(
        START + timedelta(minutes=10)
    ) is False


def test_cooldown_does_not_consume_quota(dynamodb):
    repository = make_repository(dynamodb)

    assert repository.defer_until(
        START + timedelta(minutes=15)
    )

    assert read_item(dynamodb, period_key()) is None
    assert read_item(dynamodb, minute_key(START)) is None


def test_cooldown_shared_between_workers(dynamodb):
    first = make_repository(dynamodb)
    second = make_repository(dynamodb)

    assert first.defer_until(
        START + timedelta(minutes=15)
    )

    assert second.reserve(
        START + timedelta(minutes=5)
    ) is False


def test_naive_cooldown_deadline_rejected(dynamodb):
    repository = make_repository(dynamodb)

    with pytest.raises(ValueError, match="timezone-aware"):
        repository.defer_until(
            START.replace(tzinfo=None)
        )


def test_unexpected_cooldown_database_error():
    client = Mock()

    client.update_item.side_effect = ClientError(
        {
            "Error": {
                "Code": "AccessDeniedException",
                "Message": "Access denied",
            }
        },
        "UpdateItem",
    )

    repository = make_repository(client)

    with pytest.raises(ClientError):
        repository.defer_until(
            START + timedelta(minutes=15)
        )
