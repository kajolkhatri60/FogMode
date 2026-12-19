import json
from datetime import UTC, datetime
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from backend.models.dashboard import JourneyResponse
from backend.models.journey import JourneyStatus
from backend.repositories.journey import (
    DynamoJourneyRepository,
    hash_owner_token,
    monitor_shard,
)

NOW = int(datetime(2026, 12, 18, 4, 45, tzinfo=UTC).timestamp())

OWNER_TOKEN = "A" * 43
OTHER_TOKEN = "B" * 43


@pytest.fixture
def table():
    with mock_aws():
        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-southeast-2",
        )

        yield dynamodb.create_table(
            TableName="fogmode-journeys-test",
            KeySchema=[
                {
                    "AttributeName": "journey_id",
                    "KeyType": "HASH",
                }
            ],
            AttributeDefinitions=[
                {
                    "AttributeName": "journey_id",
                    "AttributeType": "S",
                },
                {
                    "AttributeName": "monitor_pk",
                    "AttributeType": "S",
                },
                {
                    "AttributeName": "monitor_due_at",
                    "AttributeType": "N",
                },
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "DueIndex",
                    "KeySchema": [
                        {
                            "AttributeName": "monitor_pk",
                            "KeyType": "HASH",
                        },
                        {
                            "AttributeName": "monitor_due_at",
                            "KeyType": "RANGE",
                        },
                    ],
                    "Projection": {
                        "ProjectionType": "KEYS_ONLY",
                    },
                }
            ],
            BillingMode="PAY_PER_REQUEST",
        )


@pytest.fixture
def repository(table):
    return DynamoJourneyRepository(table)


@pytest.fixture
def journey():
    path = Path("data/scenarios/journey_normal.json")

    payload = json.loads(path.read_text())

    payload.update(
        {
            "journey_id": "j_test_001",
            "version": 1,
            "status": "ACTIVE",
            "next_evaluation_at": ("2026-12-18T04:46:00Z"),
        }
    )

    return JourneyResponse.model_validate(payload)


def create(repository, journey, due=NOW, until=NOW + 3600):
    return repository.create(
        journey,
        OWNER_TOKEN,
        monitor_due_at=due,
        monitor_until_epoch=until,
        now_epoch=NOW,
    )


def get_item(table, journey):
    return table.get_item(
        Key={"journey_id": journey.journey_id},
        ConsistentRead=True,
    ).get("Item")


def make_update(lease, **changes):
    updates = {
        "version": lease.journey.version + 1,
    }

    updates.update(changes)

    return lease.journey.model_copy(update=updates)


def test_owner_token_is_hashed():
    digest = hash_owner_token(OWNER_TOKEN)

    assert digest.startswith("sha256:")
    assert len(digest) == 71
    assert OWNER_TOKEN not in digest


@pytest.mark.parametrize(
    "token",
    ["", "short", "invalid token", None],
)
def test_invalid_owner_token(token):
    with pytest.raises(ValueError):
        hash_owner_token(token)


def test_sharding_is_deterministic():
    first = monitor_shard("j_test_001")

    assert first == monitor_shard("j_test_001")

    assert first in {
        "ACTIVE#00",
        "ACTIVE#01",
        "ACTIVE#02",
        "ACTIVE#03",
    }


def test_create_and_retrieve_journey(repository, journey):
    assert create(repository, journey)

    loaded = repository.get_owned(
        journey.journey_id,
        OWNER_TOKEN,
        NOW,
    )

    assert loaded == journey


def test_raw_owner_token_not_stored(repository, table, journey):
    assert create(repository, journey)

    item = get_item(table, journey)

    assert item["owner_hash"] == hash_owner_token(OWNER_TOKEN)

    assert OWNER_TOKEN not in str(item)


def test_private_metadata_not_exposed(repository, journey):
    assert create(repository, journey)

    loaded = repository.get_owned(
        journey.journey_id,
        OWNER_TOKEN,
        NOW,
    )

    public = loaded.model_dump()

    assert "owner_hash" not in public
    assert "monitor_pk" not in public
    assert "lease_id" not in public


def test_unauthorized_journey_read(repository, journey):
    assert create(repository, journey)

    assert (
        repository.get_owned(
            journey.journey_id,
            OTHER_TOKEN,
            NOW,
        )
        is None
    )


def test_missing_journey(repository):
    assert (
        repository.get_owned(
            "not-found",
            OWNER_TOKEN,
            NOW,
        )
        is None
    )


def test_duplicate_creation_rejected(repository, journey):
    assert create(repository, journey)
    assert not create(repository, journey)


def test_new_journey_version_must_be_one(repository, journey):
    invalid = journey.model_copy(update={"version": 2})

    with pytest.raises(ValueError, match="version"):
        create(repository, invalid)


def test_new_journey_must_be_active(repository, journey):
    invalid = journey.model_copy(update={"status": JourneyStatus.CANCELLED})

    with pytest.raises(ValueError, match="active"):
        create(repository, invalid)


def test_invalid_monitoring_window(repository, journey):
    with pytest.raises(ValueError, match="monitoring window"):
        create(
            repository,
            journey,
            due=NOW + 3600,
            until=NOW + 3600,
        )


def test_find_due_journey(repository, journey):
    assert create(repository, journey)

    shard = int(monitor_shard(journey.journey_id).split("#")[1])

    page = repository.query_due_page(shard, NOW)

    assert journey.journey_id in page.journey_ids


def test_future_journey_not_due(repository, journey):
    assert create(
        repository,
        journey,
        due=NOW + 60,
    )

    shard = int(monitor_shard(journey.journey_id).split("#")[1])

    page = repository.query_due_page(shard, NOW)

    assert page.journey_ids == ()


def test_first_monitoring_claim(repository, journey):
    assert create(repository, journey)

    lease = repository.claim_due(journey.journey_id, NOW)

    assert lease is not None
    assert lease.journey.version == 1
    assert lease.expires_at_epoch == NOW + 45


def test_duplicate_monitoring_claim(repository, journey):
    assert create(repository, journey)

    assert repository.claim_due(journey.journey_id, NOW) is not None

    assert repository.claim_due(journey.journey_id, NOW + 1) is None


def test_expired_monitoring_lease_reclaimed(repository, journey):
    assert create(repository, journey)

    first = repository.claim_due(journey.journey_id, NOW)

    second = repository.claim_due(journey.journey_id, NOW + 45)

    assert second is not None
    assert first.lease_id != second.lease_id


def test_monitoring_commit_increments_version(repository, journey):
    assert create(repository, journey)

    lease = repository.claim_due(journey.journey_id, NOW)

    updated = make_update(lease)

    assert repository.complete_monitor(
        lease,
        updated,
        NOW + 1,
        next_due_epoch=NOW + 60,
    )

    loaded = repository.get_owned(
        journey.journey_id,
        OWNER_TOKEN,
        NOW + 2,
    )

    assert loaded.version == 2

    assert (
        repository.claim_due(
            journey.journey_id,
            NOW + 59,
        )
        is None
    )


def test_cancel_requires_correct_owner(repository, journey):
    assert create(repository, journey)

    assert (
        repository.cancel(
            journey.journey_id,
            OTHER_TOKEN,
            1,
            NOW + 1,
        )
        is None
    )


def test_cancel_requires_correct_version(repository, journey):
    assert create(repository, journey)

    assert (
        repository.cancel(
            journey.journey_id,
            OWNER_TOKEN,
            5,
            NOW + 1,
        )
        is None
    )


def test_cancellation_removes_monitoring_fields(repository, table, journey):
    assert create(repository, journey)

    cancelled = repository.cancel(
        journey.journey_id,
        OWNER_TOKEN,
        1,
        NOW + 1,
    )

    assert cancelled.status == JourneyStatus.CANCELLED
    assert cancelled.version == 2
    assert cancelled.next_evaluation_at is None

    item = get_item(table, journey)

    assert "monitor_pk" not in item
    assert "monitor_due_at" not in item
    assert "ttl_epoch" in item


def test_cancelled_journey_cannot_be_claimed(repository, journey):
    assert create(repository, journey)

    repository.cancel(
        journey.journey_id,
        OWNER_TOKEN,
        1,
        NOW + 1,
    )

    assert (
        repository.claim_due(
            journey.journey_id,
            NOW + 60,
        )
        is None
    )


def test_cancellation_invalidates_inflight_worker(repository, journey):
    assert create(repository, journey)

    lease = repository.claim_due(journey.journey_id, NOW)

    cancelled = repository.cancel(
        journey.journey_id,
        OWNER_TOKEN,
        1,
        NOW + 1,
    )

    assert cancelled is not None

    assert not repository.complete_monitor(
        lease,
        make_update(lease),
        NOW + 2,
        next_due_epoch=NOW + 60,
    )


def test_expired_worker_cannot_commit(repository, journey):
    assert create(repository, journey)

    lease = repository.claim_due(journey.journey_id, NOW)

    assert not repository.complete_monitor(
        lease,
        make_update(lease),
        NOW + 45,
        next_due_epoch=NOW + 60,
    )


def test_new_worker_fences_out_old_worker(repository, journey):
    assert create(repository, journey)

    old = repository.claim_due(journey.journey_id, NOW)

    new = repository.claim_due(journey.journey_id, NOW + 45)

    assert repository.complete_monitor(
        new,
        make_update(new),
        NOW + 46,
        next_due_epoch=NOW + 120,
    )

    assert not repository.complete_monitor(
        old,
        make_update(old),
        NOW + 47,
        next_due_epoch=NOW + 120,
    )


def test_monitor_cannot_skip_versions(repository, journey):
    assert create(repository, journey)

    lease = repository.claim_due(journey.journey_id, NOW)

    with pytest.raises(ValueError, match="version"):
        repository.complete_monitor(
            lease,
            make_update(lease, version=5),
            NOW + 1,
            next_due_epoch=NOW + 60,
        )


def test_monitoring_expires_automatically(repository, journey):
    assert create(
        repository,
        journey,
        until=NOW + 60,
    )

    lease = repository.claim_due(
        journey.journey_id,
        NOW + 60,
    )

    assert repository.finish_expired(lease, NOW + 61)

    completed = repository.get_owned(
        journey.journey_id,
        OWNER_TOKEN,
        NOW + 62,
    )

    assert completed.status == JourneyStatus.COMPLETED
    assert completed.next_evaluation_at is None
    assert completed.version == 2


def test_monitor_worker_reassesses_due_replay_journey(
    repository,
    journey,
):
    from unittest.mock import MagicMock

    from backend.services.monitor_worker import JourneyMonitorWorker

    assert create(repository, journey)

    resolver = MagicMock()

    worker = JourneyMonitorWorker(
        journey_repo=repository,
        resolver=resolver,
        clock=lambda: datetime.fromtimestamp(NOW, tz=UTC),
    )

    result = worker.run_once()

    assert result.claimed == 1
    assert result.evaluated == 1
    assert result.completed == 1
    assert result.errors == 0

    stored = repository.get_owned(
        journey.journey_id,
        OWNER_TOKEN,
        NOW,
    )

    assert stored is not None
    assert stored.version == journey.version + 1
    assert stored.data_mode.value == "REPLAY"

    assert stored.assessment.available_seconds < (journey.assessment.available_seconds)

    assert stored.legs[0].scheduled_arrival == (journey.legs[0].scheduled_arrival)

    assert stored.next_evaluation_at > datetime.fromtimestamp(NOW, tz=UTC)

    resolver.refresh_service.get_evidence.assert_not_called()

    # A duplicate invocation must not immediately evaluate again.
    duplicate = worker.run_once()

    assert duplicate.claimed == 0


def test_monitor_worker_expires_monitoring_window(
    repository,
    journey,
):
    from unittest.mock import MagicMock

    from backend.services.monitor_worker import JourneyMonitorWorker

    assert create(
        repository,
        journey,
        due=NOW,
        until=NOW + 60,
    )

    clock = datetime.fromtimestamp(NOW + 61, tz=UTC)

    worker = JourneyMonitorWorker(
        journey_repo=repository,
        resolver=MagicMock(),
        clock=lambda: clock,
    )

    result = worker.run_once()

    assert result.expired == 1
    assert result.errors == 0

    stored = repository.get_owned(
        journey.journey_id,
        OWNER_TOKEN,
        NOW + 61,
    )

    assert stored is not None
    assert stored.status == JourneyStatus.COMPLETED
    assert stored.next_evaluation_at is None


def test_monitor_worker_persists_published_alert(
    repository,
    journey,
):
    from unittest.mock import MagicMock

    from backend.models.dashboard import PublishStatus
    from backend.services.monitor_alerts import (
        PersistentMonitorAlerts,
    )
    from backend.services.monitor_worker import (
        JourneyMonitorWorker,
    )

    assert create(repository, journey)

    activity = boto3.resource(
        "dynamodb",
        region_name="ap-southeast-2",
    ).create_table(
        TableName="fogmode-monitor-activity-test",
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

    sns = boto3.client(
        "sns",
        region_name="ap-southeast-2",
    )

    topic_arn = sns.create_topic(Name="fogmode-monitor-test")["TopicArn"]

    alerts = PersistentMonitorAlerts(
        activity_table=activity,
        sns_client=sns,
        topic_arn=topic_arn,
    )

    worker = JourneyMonitorWorker(
        journey_repo=repository,
        resolver=MagicMock(),
        alerts=alerts,
        clock=lambda: datetime.fromtimestamp(
            NOW,
            tz=UTC,
        ),
    )

    result = worker.run_once()

    assert result.completed == 1
    assert result.errors == 0

    stored = repository.get_owned(
        journey.journey_id,
        OWNER_TOKEN,
        NOW,
    )

    assert stored is not None
    assert stored.version == journey.version + 1
    assert stored.latest_alert is not None

    assert stored.latest_alert.publish_status == (PublishStatus.PUBLISHED)

    records = activity.scan()["Items"]

    assert len(records) == 1

    assert records[0]["publish_status"] == "PUBLISHED"

    # Repeated scheduler invocation does not duplicate the alert.

    assert worker.run_once().claimed == 0
    assert activity.scan()["Count"] == 1


def test_switch_connection_persists_and_remains_monitored(repository, journey):
    from unittest.mock import MagicMock

    from backend.handlers.journey_api import handle_request
    from backend.services.journey import JourneyService
    from backend.services.rescue_service import build_rescue_plan

    now = datetime.fromtimestamp(NOW, tz=UTC)

    assert repository.create(
        journey,
        OWNER_TOKEN,
        monitor_due_at=NOW,
        monitor_until_epoch=NOW + 3600,
        now_epoch=NOW,
    )

    service = JourneyService(
        repository,
        MagicMock(),
        clock=lambda: now,
    )

    plan = build_rescue_plan(journey, now=now)

    option = next(
        item
        for item in plan.options
        if item.kind == "ALTERNATE_TRAIN" and item.feasible
    )

    def request(owner):
        return handle_request(
            {
                "rawPath": f"/v1/journeys/{journey.journey_id}/switch",
                "headers": {
                    "Authorization": f"Bearer {owner}",
                },
                "requestContext": {
                    "http": {"method": "POST"},
                },
                "body": json.dumps(
                    {
                        "option_id": option.option_id,
                        "expected_version": journey.version,
                    }
                ),
            },
            service,
        )

    denied = request("B" * 43)
    assert denied["statusCode"] == 404

    response = request(OWNER_TOKEN)
    assert response["statusCode"] == 200, response

    updated = JourneyResponse.model_validate_json(response["body"])

    assert updated.journey_id == journey.journey_id
    assert updated.version == journey.version + 1
    assert updated.legs[0] == journey.legs[0]
    assert updated.legs[1].train_number == option.train_number
    assert updated.passenger_profile == journey.passenger_profile
    assert updated.latest_alert is None
    assert (
        repository.get_owned(
            updated.journey_id,
            OWNER_TOKEN,
            NOW,
        )
        == updated
    )

    assert request(OWNER_TOKEN)["statusCode"] == 409

    lease = repository.claim_due(
        updated.journey_id,
        NOW + 60,
    )

    assert lease is not None
    assert lease.journey.legs[1] == updated.legs[1]


def test_switch_rejects_unknown_option(repository, journey):
    from unittest.mock import MagicMock

    from backend.services.journey import (
        JourneyConflictError,
        JourneyService,
    )

    assert repository.create(
        journey,
        OWNER_TOKEN,
        monitor_due_at=NOW,
        monitor_until_epoch=NOW + 3600,
        now_epoch=NOW,
    )

    service = JourneyService(
        repository,
        MagicMock(),
        clock=lambda: datetime.fromtimestamp(NOW, tz=UTC),
    )

    with pytest.raises(JourneyConflictError):
        service.switch(
            journey.journey_id,
            OWNER_TOKEN,
            "invalid-option",
            journey.version,
        )

    assert (
        repository.get_owned(
            journey.journey_id,
            OWNER_TOKEN,
            NOW,
        )
        == journey
    )
