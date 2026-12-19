import base64
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import boto3
import pytest
from moto import mock_aws

from backend.handlers.journey_api import handle_request
from backend.models.dashboard import JourneyResponse
from backend.models.journey import JourneyLegInput
from backend.repositories.journey import DynamoJourneyRepository
from backend.services.journey import JourneyService
from backend.services.replay_resolver import ReplayJourneyResolver

NOW = datetime(2026, 12, 18, 4, 45, tzinfo=UTC)

OWNER_TOKEN = "A" * 43
OTHER_TOKEN = "B" * 43

FIXTURE_PATH = Path("data/scenarios/journey_normal.json")


@pytest.fixture
def api():
    with mock_aws():
        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-southeast-2",
        )

        table = dynamodb.create_table(
            TableName="fogmode-journeys-api-test",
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

        repository = DynamoJourneyRepository(table)

        resolver = ReplayJourneyResolver(
            fixture_path=FIXTURE_PATH,
            enabled=True,
        )

        service = JourneyService(
            repository=repository,
            resolver=resolver,
            clock=Mock(return_value=NOW),
        )

        yield SimpleNamespace(
            service=service,
            repository=repository,
            table=table,
        )


def make_request_body():
    fixture = JourneyResponse.model_validate_json(
        FIXTURE_PATH.read_text()
    )

    return {
        "legs": [
            {
                field: leg.model_dump(mode="json")[field]
                for field in JourneyLegInput.model_fields
            }
            for leg in fixture.legs
        ],
        "connection_station": fixture.connection_station,
        "passenger_profile": (
            fixture.passenger_profile.model_dump(mode="json")
        ),
        "data_mode": "REPLAY",
    }


def make_event(
    method,
    path,
    body=None,
    token=OWNER_TOKEN,
    key="test-request-001",
):
    headers = {
        "Content-Type": "application/json",
    }

    if token is not None:
        headers["Authorization"] = f"Bearer {token}"

    if key is not None:
        headers["Idempotency-Key"] = key

    return {
        "version": "2.0",
        "rawPath": path,
        "headers": headers,
        "body": json.dumps(body) if body is not None else None,
        "isBase64Encoded": False,
        "requestContext": {
            "requestId": "req_test_001",
            "http": {
                "method": method,
            },
        },
    }


def call(
    api,
    method,
    path,
    body=None,
    token=OWNER_TOKEN,
    key="test-request-001",
):
    event = make_event(
        method,
        path,
        body,
        token,
        key,
    )

    response = handle_request(event, api.service)

    return response["statusCode"], json.loads(
        response["body"]
    )


def create(api):
    status, body = call(
        api,
        "POST",
        "/v1/journeys",
        make_request_body(),
    )

    assert status == 201

    return body


def test_create_journey(api):
    journey = create(api)

    assert journey["journey_id"].startswith("j_")
    assert journey["status"] == "ACTIVE"
    assert journey["version"] == 1
    assert journey["data_mode"] == "REPLAY"
    assert len(journey["legs"]) == 2
    assert "assessment" in journey


def test_get_created_journey(api):
    original = create(api)

    status, journey = call(
        api,
        "GET",
        f"/v1/journeys/{original['journey_id']}",
    )

    assert status == 200
    assert journey == original


def test_private_metadata_not_exposed(api):
    journey = create(api)

    assert "owner_hash" not in journey
    assert "creation_request_hash" not in journey
    assert "creation_response_json" not in journey
    assert "monitor_pk" not in journey
    assert "lease_id" not in journey


def test_duplicate_creation_returns_original(api):
    first = create(api)
    second = create(api)

    assert first == second

    # Scan is used only inside this isolated test.
    assert api.table.scan()["Count"] == 1


def test_idempotency_survives_journey_mutation(api):
    original = create(api)

    status, cancelled = call(
        api,
        "PATCH",
        f"/v1/journeys/{original['journey_id']}",
        {
            "status": "CANCELLED",
            "expected_version": 1,
        },
    )

    assert status == 200
    assert cancelled["version"] == 2

    repeated = create(api)

    assert repeated == original
    assert api.table.scan()["Count"] == 1


def test_idempotency_key_conflicting_body(api):
    create(api)

    request = make_request_body()
    request["legs"][0]["coach"] = "TEST"

    status, body = call(
        api,
        "POST",
        "/v1/journeys",
        request,
    )

    assert status == 409
    assert body["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_idempotency_is_isolated_per_owner(api):
    first = create(api)

    status, second = call(
        api,
        "POST",
        "/v1/journeys",
        make_request_body(),
        token=OTHER_TOKEN,
    )

    assert status == 201
    assert first["journey_id"] != second["journey_id"]


def test_unauthorized_journey_access(api):
    journey = create(api)

    status, body = call(
        api,
        "GET",
        f"/v1/journeys/{journey['journey_id']}",
        token=OTHER_TOKEN,
    )

    assert status == 404
    assert body["error"]["code"] == "NOT_FOUND"


def test_missing_authorization(api):
    status, body = call(
        api,
        "POST",
        "/v1/journeys",
        make_request_body(),
        token=None,
    )

    assert status == 401
    assert body["error"]["code"] == "UNAUTHENTICATED"


def test_invalid_guest_token(api):
    status, body = call(
        api,
        "GET",
        "/v1/journeys/j_unknown",
        token="short",
    )

    assert status == 401
    assert body["error"]["code"] == "UNAUTHENTICATED"


def test_missing_idempotency_key(api):
    status, body = call(
        api,
        "POST",
        "/v1/journeys",
        make_request_body(),
        key=None,
    )

    assert status == 400
    assert body["error"]["code"] == "INVALID_REQUEST"


def test_cancel_journey(api):
    original = create(api)

    status, journey = call(
        api,
        "PATCH",
        f"/v1/journeys/{original['journey_id']}",
        {
            "status": "CANCELLED",
            "expected_version": 1,
        },
    )

    assert status == 200
    assert journey["status"] == "CANCELLED"
    assert journey["version"] == 2
    assert journey["next_evaluation_at"] is None


def test_complete_journey(api):
    original = create(api)

    status, journey = call(
        api,
        "PATCH",
        f"/v1/journeys/{original['journey_id']}",
        {
            "status": "COMPLETED",
            "expected_version": 1,
        },
    )

    assert status == 200
    assert journey["status"] == "COMPLETED"
    assert journey["version"] == 2


def test_stale_version_returns_conflict(api):
    original = create(api)

    path = f"/v1/journeys/{original['journey_id']}"

    status, _ = call(
        api,
        "PATCH",
        path,
        {
            "status": "CANCELLED",
            "expected_version": 1,
        },
    )

    assert status == 200

    status, body = call(
        api,
        "PATCH",
        path,
        {
            "status": "COMPLETED",
            "expected_version": 1,
        },
    )

    assert status == 409
    assert body["error"]["code"] == "VERSION_CONFLICT"


def test_unauthorized_cancellation(api):
    journey = create(api)

    status, body = call(
        api,
        "PATCH",
        f"/v1/journeys/{journey['journey_id']}",
        {
            "status": "CANCELLED",
            "expected_version": 1,
        },
        token=OTHER_TOKEN,
    )

    assert status == 404
    assert body["error"]["code"] == "NOT_FOUND"


def test_invalid_connection_rejected(api):
    request = make_request_body()
    request["connection_station"] = "XYZ"

    status, body = call(
        api,
        "POST",
        "/v1/journeys",
        request,
    )

    assert status == 422
    assert body["error"]["code"] == "INVALID_CONNECTION"


def test_unsupported_replay_itinerary_rejected(api):
    request = make_request_body()
    request["legs"][0]["train_number"] = "99999"

    status, body = call(
        api,
        "POST",
        "/v1/journeys",
        request,
    )

    assert status == 422
    assert body["error"]["code"] == "INVALID_CONNECTION"


def test_disabled_replay_returns_unavailable(api):
    api.service.resolver.enabled = False

    status, body = call(
        api,
        "POST",
        "/v1/journeys",
        make_request_body(),
    )

    assert status == 503
    assert body["error"]["code"] == "DATA_UNAVAILABLE"
    assert api.table.scan()["Count"] == 0


def test_live_mode_does_not_fabricate_data(api):
    request = make_request_body()
    request["data_mode"] = "LIVE"

    status, body = call(
        api,
        "POST",
        "/v1/journeys",
        request,
    )

    assert status == 503
    assert body["error"]["code"] == "DATA_UNAVAILABLE"


def test_malformed_json_returns_bad_request(api):
    event = make_event(
        "POST",
        "/v1/journeys",
    )

    event["body"] = "{not valid JSON"

    response = handle_request(event, api.service)

    assert response["statusCode"] == 400
    assert json.loads(
        response["body"]
    )["error"]["code"] == "INVALID_REQUEST"


def test_base64_encoded_json_body(api):
    event = make_event(
        "POST",
        "/v1/journeys",
        make_request_body(),
    )

    event["body"] = base64.b64encode(
        event["body"].encode("utf-8")
    ).decode("ascii")

    event["isBase64Encoded"] = True

    response = handle_request(event, api.service)

    assert response["statusCode"] == 201


def test_missing_journey_returns_not_found(api):
    status, body = call(
        api,
        "GET",
        "/v1/journeys/j_missing",
    )

    assert status == 404
    assert body["error"]["code"] == "NOT_FOUND"


def test_response_disables_shared_caching(api):
    event = make_event(
        "POST",
        "/v1/journeys",
        make_request_body(),
    )

    response = handle_request(event, api.service)

    assert response["headers"]["Cache-Control"] == "no-store"


def test_unexpected_error_is_sanitized(api, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("Sensitive internal database details")

    monkeypatch.setattr(api.service, "get", fail)

    status, body = call(
        api,
        "GET",
        "/v1/journeys/j_unknown",
    )

    assert status == 500
    assert body["error"]["code"] == "INTERNAL_ERROR"

    assert "Sensitive internal" not in json.dumps(body)
