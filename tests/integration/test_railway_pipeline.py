from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import boto3
import httpx
import pytest
from moto import mock_aws

from backend.models.railway import Freshness, TrainRunIdentity
from backend.railway.client import RailRadarClient
from backend.repositories.quota import (
    DynamoQuotaRepository,
    QuotaPolicy,
)
from backend.repositories.train_cache import DynamoTrainCacheRepository
from backend.services.railway_refresh import (
    EvidenceMode,
    RailwayRefreshService,
)

NOW = datetime(2026, 12, 18, 4, 45, tzinfo=UTC)

RUN = TrainRunIdentity(
    train_number="12919",
    origin_start_date=date(2026, 12, 17),
)


def make_payload(
    platform="2",
    updated_at=None,
    start_date="2026-12-17",
):
    updated = updated_at or NOW - timedelta(minutes=1)

    return {
        "trainNumber": "12919",
        "startDate": start_date,
        "lastUpdatedAt": updated.isoformat(),
        "status": "running",
        "isLive": True,
        "trackingMode": "real-time",
        "route": [
            {
                "stationCode": "KYN",
                "sequence": 8,
                "isHalt": True,
                "status": "upcoming",
                "scheduledArrival": "2026-12-18T04:30:00Z",
                "scheduledDeparture": "2026-12-18T04:35:00Z",
                "actualArrival": "2026-12-18T05:03:00Z",
                "actualDeparture": "2026-12-18T05:08:00Z",
                "provenance": "predicted",
                "platform": platform,
            }
        ],
    }


def success_response(**kwargs):
    return httpx.Response(
        200,
        json={
            "success": True,
            "data": make_payload(**kwargs),
        },
    )


@pytest.fixture
def pipeline():
    with mock_aws():
        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-southeast-2",
        )

        low_level_client = boto3.client(
            "dynamodb",
            region_name="ap-southeast-2",
        )

        cache_table = dynamodb.create_table(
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

        dynamodb.create_table(
            TableName="fogmode-activity-test",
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

        policy = QuotaPolicy(
            period_start=NOW - timedelta(days=1),
            period_end=NOW + timedelta(days=1),
            period_limit=1,
        )

        cache = DynamoTrainCacheRepository(cache_table)

        quota = DynamoQuotaRepository(
            low_level_client,
            "fogmode-activity-test",
            policy,
        )

        requests = []
        responses = []

        def handler(request):
            requests.append(request)

            assert request.url.path in {
                "/v1/trains/12919/live",
                "/v1/trains/12101/live",
            }

            if not responses:
                pytest.fail("Unexpected external request")

            return responses.pop(0)

        clock = Mock(return_value=NOW)

        with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
            client = RailRadarClient(
                api_key="test-key",
                http_client=http_client,
            )

            service = RailwayRefreshService(
                client=client,
                cache=cache,
                quota=quota,
                clock=clock,
            )

            yield SimpleNamespace(
                service=service,
                cache=cache,
                quota=quota,
                clock=clock,
                requests=requests,
                responses=responses,
            )


def get_evidence(pipeline, station="KYN", sequence=8):
    return pipeline.service.get_evidence(
        run=RUN,
        station_code=station,
        stop_sequence=sequence,
        interchange_epoch=int((NOW + timedelta(minutes=20)).timestamp()),
        at_risk=True,
    )


def expand_quota(pipeline):
    existing = pipeline.quota.policy

    pipeline.quota.policy = QuotaPolicy(
        period_start=existing.period_start,
        period_end=existing.period_end,
        period_limit=20,
    )


def test_initial_live_refresh(pipeline):
    pipeline.responses.append(success_response())

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.LIVE
    assert evidence.snapshot is not None
    assert evidence.snapshot.platform == "2"

    # Predicted timestamps must not become actual arrivals.
    assert evidence.snapshot.actual_arrival is None
    assert evidence.snapshot.expected_arrival is not None

    assert len(pipeline.requests) == 1

    stored = pipeline.cache.get(RUN, int(NOW.timestamp()))

    assert stored.revision == 1
    assert len(stored.snapshots) == 1


def test_multiple_passengers_reuse_one_api_call(pipeline):
    pipeline.responses.append(success_response())

    first = get_evidence(pipeline)

    for _ in range(100):
        passenger = get_evidence(pipeline)

        assert passenger.mode == EvidenceMode.CACHED
        assert passenger.snapshot == first.snapshot

    assert len(pipeline.requests) == 1


def test_quota_exhaustion_preserves_cached_data(pipeline):
    pipeline.responses.append(success_response())

    get_evidence(pipeline)

    pipeline.clock.return_value = NOW + timedelta(minutes=10)

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.CACHED
    assert evidence.reason == "QUOTA_DEFERRED"
    assert evidence.snapshot.freshness == Freshness.STALE

    assert len(pipeline.requests) == 1


def test_provider_failure_preserves_observation(pipeline):
    expand_quota(pipeline)

    pipeline.responses.append(success_response())

    original = get_evidence(pipeline)

    pipeline.clock.return_value = NOW + timedelta(minutes=6)

    pipeline.responses.append(httpx.Response(503))

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.CACHED
    assert evidence.snapshot.platform == original.snapshot.platform
    assert evidence.snapshot.freshness == Freshness.STALE
    assert len(pipeline.requests) == 2


def test_rate_limiting_deferred_retry(pipeline):
    expand_quota(pipeline)

    pipeline.responses.append(success_response())

    get_evidence(pipeline)

    pipeline.clock.return_value = NOW + timedelta(minutes=3)

    pipeline.responses.append(httpx.Response(429))

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.CACHED
    assert evidence.reason == "RATE_LIMITED"

    again = get_evidence(pipeline)

    assert again.mode == EvidenceMode.CACHED
    assert len(pipeline.requests) == 2


def test_platform_change_is_persisted(pipeline):
    expand_quota(pipeline)

    pipeline.responses.append(success_response())

    get_evidence(pipeline)

    pipeline.clock.return_value = NOW + timedelta(minutes=3)

    pipeline.responses.append(
        success_response(
            platform="7",
            updated_at=NOW + timedelta(minutes=2),
        )
    )

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.LIVE
    assert evidence.snapshot.platform == "7"
    assert len(pipeline.requests) == 2


def test_wrong_dated_train_is_rejected(pipeline):
    pipeline.responses.append(success_response(start_date="2026-12-16"))

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.UNAVAILABLE
    assert evidence.snapshot is None
    assert len(pipeline.requests) == 1


def test_older_update_cannot_overwrite_newer_platform(pipeline):
    expand_quota(pipeline)

    pipeline.responses.append(success_response(platform="7"))

    get_evidence(pipeline)

    pipeline.clock.return_value = NOW + timedelta(minutes=3)

    pipeline.responses.append(
        success_response(
            platform="2",
            updated_at=NOW - timedelta(minutes=5),
        )
    )

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.CACHED
    assert evidence.snapshot.platform == "7"

    assert evidence.reason == ("STRONGER_CACHED_EVIDENCE_RETAINED")


def test_missing_station_is_not_fabricated(pipeline):
    pipeline.responses.append(success_response())

    evidence = get_evidence(
        pipeline,
        station="NDLS",
        sequence=100,
    )

    assert evidence.mode == EvidenceMode.UNAVAILABLE
    assert evidence.snapshot is None


def test_cold_cache_provider_failure(pipeline):
    pipeline.responses.append(httpx.Response(503))

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.UNAVAILABLE
    assert evidence.snapshot is None


def test_refresh_lease_prevents_extra_request(pipeline):
    lease = pipeline.cache.claim(
        RUN,
        int(NOW.timestamp()),
    )

    assert lease is not None

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.UNAVAILABLE
    assert len(pipeline.requests) == 0


def test_quota_denial_prevents_external_request(pipeline):
    assert pipeline.quota.reserve(NOW)

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.UNAVAILABLE
    assert evidence.reason == "QUOTA_DEFERRED"
    assert len(pipeline.requests) == 0


def test_missing_live_confirmation_preserves_unknown_freshness(
    pipeline,
):
    payload = make_payload()
    del payload["isLive"]

    pipeline.responses.append(
        httpx.Response(
            200,
            json={
                "success": True,
                "data": payload,
            },
        )
    )

    evidence = get_evidence(pipeline)

    assert evidence.snapshot is not None
    assert evidence.snapshot.source_updated_at is None
    assert evidence.snapshot.freshness == Freshness.UNKNOWN


def test_known_observation_not_replaced_by_unverified_update(
    pipeline,
):
    expand_quota(pipeline)

    pipeline.responses.append(success_response(platform="7"))

    first = get_evidence(pipeline)

    assert first.snapshot.source_updated_at is not None

    pipeline.clock.return_value = NOW + timedelta(minutes=3)

    payload = make_payload(
        platform="2",
        updated_at=NOW + timedelta(minutes=2),
    )

    del payload["isLive"]

    pipeline.responses.append(
        httpx.Response(
            200,
            json={
                "success": True,
                "data": payload,
            },
        )
    )

    evidence = get_evidence(pipeline)

    assert evidence.mode == EvidenceMode.CACHED
    assert evidence.snapshot.platform == "7"
    assert evidence.snapshot.source_updated_at == (first.snapshot.source_updated_at)


def test_rate_limit_on_one_train_blocks_other_train(pipeline):
    expand_quota(pipeline)

    pipeline.responses.append(httpx.Response(429))

    first = get_evidence(pipeline)

    assert first.reason == "RATE_LIMITED"
    assert len(pipeline.requests) == 1

    another_run = TrainRunIdentity(
        train_number="12101",
        origin_start_date=date(2026, 12, 18),
    )

    pipeline.clock.return_value = NOW + timedelta(minutes=5)

    second = pipeline.service.get_evidence(
        run=another_run,
        station_code="KYN",
        stop_sequence=2,
        at_risk=True,
    )

    assert second.mode == EvidenceMode.UNAVAILABLE
    assert second.reason == "QUOTA_DEFERRED"

    assert len(pipeline.requests) == 1


def test_two_train_quota_recovery_reuses_first_train(pipeline):
    expand_quota(pipeline)

    outbound_run = TrainRunIdentity(
        train_number="12101",
        origin_start_date=date(2026, 12, 18),
    )

    pipeline.responses.append(success_response())

    inbound = get_evidence(pipeline)

    assert inbound.mode == EvidenceMode.LIVE
    assert len(inbound.run_snapshots) == 1
    assert len(pipeline.requests) == 1

    def outbound_evidence():
        return pipeline.service.get_evidence(
            run=outbound_run,
            station_code="KYN",
            stop_sequence=2,
            at_risk=True,
        )

    # The distributed pacer must prevent the second immediate request.
    outbound = outbound_evidence()

    assert outbound.mode == EvidenceMode.UNAVAILABLE
    assert outbound.reason == "QUOTA_DEFERRED"
    assert outbound.refresh_after_epoch == int(NOW.timestamp()) + 60
    assert len(pipeline.requests) == 1

    # Retrying too early must not consume additional provider quota.
    pipeline.clock.return_value = NOW + timedelta(seconds=20)

    early = outbound_evidence()

    assert early.mode == EvidenceMode.UNAVAILABLE
    assert early.refresh_after_epoch == int(NOW.timestamp()) + 60
    assert len(pipeline.requests) == 1

    # Advance the test clock instead of actually sleeping.
    pipeline.clock.return_value = NOW + timedelta(seconds=60)

    reused = get_evidence(pipeline)

    assert reused.mode == EvidenceMode.CACHED
    assert len(reused.run_snapshots) == 1
    assert len(pipeline.requests) == 1

    payload = make_payload(
        start_date="2026-12-18",
        updated_at=NOW + timedelta(seconds=60),
    )

    payload["trainNumber"] = "12101"
    payload["route"][0]["sequence"] = 2

    pipeline.responses.append(
        httpx.Response(
            200,
            json={
                "success": True,
                "data": payload,
            },
        )
    )

    recovered = outbound_evidence()

    assert recovered.mode == EvidenceMode.LIVE
    assert recovered.snapshot.train_number == "12101"
    assert recovered.snapshot.origin_start_date == outbound_run.origin_start_date
    assert len(recovered.run_snapshots) == 1

    # Exactly one external attempt per train.
    assert len(pipeline.requests) == 2
    assert pipeline.requests[0].url.path == "/v1/trains/12919/live"
    assert pipeline.requests[1].url.path == "/v1/trains/12101/live"


def test_complete_live_journey_api_recovers_after_quota_deferral(
    pipeline,
):
    import json
    from pathlib import Path

    from backend.handlers.journey_api import handle_request
    from backend.models.dashboard import JourneyResponse
    from backend.models.journey import JourneyLegInput
    from backend.repositories.journey import DynamoJourneyRepository
    from backend.services.journey import JourneyService
    from backend.services.live_resolver import CompositeJourneyResolver
    from backend.services.replay_resolver import ReplayJourneyResolver

    expand_quota(pipeline)

    fixture_path = Path("data/scenarios/journey_normal.json")

    fixture = JourneyResponse.model_validate_json(fixture_path.read_text())

    request_body = {
        "legs": [
            leg.model_dump(
                mode="json",
                include=set(JourneyLegInput.model_fields),
            )
            for leg in fixture.legs
        ],
        "connection_station": fixture.connection_station,
        "passenger_profile": fixture.passenger_profile.model_dump(mode="json"),
        "data_mode": "LIVE",
    }

    inbound_payload = make_payload()

    inbound_payload["route"].insert(
        0,
        {
            "stationCode": "AAA",
            "sequence": 0,
            "isHalt": True,
            "status": "departed",
            "scheduledDeparture": "2026-12-17T16:30:00Z",
            "actualDeparture": "2026-12-17T16:35:00Z",
            "provenance": "observed",
        },
    )

    outbound_payload = {
        "trainNumber": "12101",
        "startDate": "2026-12-18",
        "lastUpdatedAt": NOW.isoformat(),
        "status": "running",
        "isLive": True,
        "trackingMode": "real-time",
        "route": [
            {
                "stationCode": "KYN",
                "sequence": 2,
                "isHalt": True,
                "status": "upcoming",
                "scheduledArrival": "2026-12-18T05:10:00Z",
                "scheduledDeparture": "2026-12-18T05:15:00Z",
                "actualArrival": "2026-12-18T05:20:00Z",
                "actualDeparture": "2026-12-18T05:25:00Z",
                "provenance": "predicted",
                "platform": "7",
            },
            {
                "stationCode": "BBB",
                "sequence": 10,
                "isHalt": True,
                "status": "upcoming",
                "scheduledArrival": "2026-12-18T08:00:00Z",
                "actualArrival": "2026-12-18T08:10:00Z",
                "provenance": "predicted",
            },
        ],
    }

    pipeline.responses.extend(
        [
            httpx.Response(
                200,
                json={
                    "success": True,
                    "data": inbound_payload,
                },
            ),
            httpx.Response(
                200,
                json={
                    "success": True,
                    "data": outbound_payload,
                },
            ),
        ]
    )

    dynamodb = boto3.resource(
        "dynamodb",
        region_name="ap-southeast-2",
    )

    journeys_table = dynamodb.create_table(
        TableName="fogmode-live-journey-pipeline-test",
        KeySchema=[
            {
                "AttributeName": "journey_id",
                "KeyType": "HASH",
            },
        ],
        AttributeDefinitions=[
            {
                "AttributeName": "journey_id",
                "AttributeType": "S",
            },
        ],
        BillingMode="PAY_PER_REQUEST",
    )

    repository = DynamoJourneyRepository(journeys_table)

    resolver = CompositeJourneyResolver(
        replay_resolver=ReplayJourneyResolver(
            fixture_path=fixture_path,
            enabled=True,
        ),
        refresh_service=pipeline.service,
        live_enabled=True,
    )

    service = JourneyService(
        repository=repository,
        resolver=resolver,
        clock=pipeline.clock,
    )

    owner_token = "A" * 43
    idempotency_key = "two-train-recovery-test"

    def request(method, path, body=None, token=owner_token):
        event = {
            "version": "2.0",
            "rawPath": path,
            "headers": {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Idempotency-Key": idempotency_key,
            },
            "body": (json.dumps(body) if body is not None else None),
            "isBase64Encoded": False,
            "requestContext": {
                "requestId": "req_live_pipeline",
                "http": {"method": method},
            },
        }

        return handle_request(event, service)

    # First attempt: inbound fetched, outbound quota-deferred.

    first = request(
        "POST",
        "/v1/journeys",
        request_body,
    )

    assert first["statusCode"] == 503
    assert json.loads(first["body"])["error"]["code"] == ("DATA_UNAVAILABLE")
    assert first["headers"]["Retry-After"] == "60"
    assert len(pipeline.requests) == 1

    # Incomplete journeys must never be persisted.

    assert journeys_table.scan()["Count"] == 0

    # An early retry must not spend additional quota.

    pipeline.clock.return_value = NOW + timedelta(seconds=20)

    early = request(
        "POST",
        "/v1/journeys",
        request_body,
    )

    assert early["statusCode"] == 503
    assert early["headers"]["Retry-After"] == "40"
    assert len(pipeline.requests) == 1
    assert journeys_table.scan()["Count"] == 0

    # Retry after cooldown: reuse inbound and fetch outbound.

    pipeline.clock.return_value = NOW + timedelta(seconds=60)

    recovered = request(
        "POST",
        "/v1/journeys",
        request_body,
    )

    assert recovered["statusCode"] == 201, recovered["body"]

    journey = JourneyResponse.model_validate_json(recovered["body"])

    assert journey.data_mode.value == "CACHED"
    assert journey.status.value == "ACTIVE"
    assert journey.version == 1

    inbound, outbound = journey.legs

    # Verify complete dated itinerary instead of interchange-only times.

    assert inbound.scheduled_departure == datetime(2026, 12, 17, 16, 30, tzinfo=UTC)

    assert inbound.scheduled_arrival == datetime(2026, 12, 18, 4, 30, tzinfo=UTC)

    assert outbound.scheduled_departure == datetime(2026, 12, 18, 5, 15, tzinfo=UTC)

    assert outbound.scheduled_arrival == datetime(2026, 12, 18, 8, 0, tzinfo=UTC)

    # Predictions must remain distinct from scheduled timestamps.

    assert inbound.interchange_snapshot.expected_arrival == datetime(
        2026, 12, 18, 5, 3, tzinfo=UTC
    )

    assert outbound.interchange_snapshot.expected_departure == datetime(
        2026, 12, 18, 5, 25, tzinfo=UTC
    )

    assert journey.assessment.available_seconds == 22 * 60

    assert journey.assessment.miss_probability is None
    assert journey.assessment.risk_level.value != "NORMAL"

    # Exactly two upstream requests for the two dated train runs.

    assert len(pipeline.requests) == 2

    assert [call.url.path for call in pipeline.requests] == [
        "/v1/trains/12919/live",
        "/v1/trains/12101/live",
    ]

    assert pipeline.requests[0].url.params["date"] == "2026-12-17"
    assert pipeline.requests[1].url.params["date"] == "2026-12-18"

    assert journeys_table.scan()["Count"] == 1

    # Verify persisted journey read-back.

    retrieved = request(
        "GET",
        f"/v1/journeys/{journey.journey_id}",
    )

    assert retrieved["statusCode"] == 200

    assert JourneyResponse.model_validate_json(retrieved["body"]) == journey

    # Duplicate creation must return the original response.

    duplicate = request(
        "POST",
        "/v1/journeys",
        request_body,
    )

    assert duplicate["statusCode"] == 201

    assert JourneyResponse.model_validate_json(duplicate["body"]) == journey

    assert journeys_table.scan()["Count"] == 1

    # Another passenger cannot access this private journey.

    unauthorized = request(
        "GET",
        f"/v1/journeys/{journey.journey_id}",
        token="B" * 43,
    )

    assert unauthorized["statusCode"] == 404

    # All retries, reads and duplicate requests reuse existing evidence.

    assert len(pipeline.requests) == 2
    assert not pipeline.responses
