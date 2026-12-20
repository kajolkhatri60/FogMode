import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import boto3
import pytest
from moto import mock_aws

from backend.handlers.journey_api import handle_request
from backend.models.dashboard import JourneyResponse
from backend.repositories.journey import DynamoJourneyRepository
from backend.services.journey import JourneyService

OWNER = "A" * 43
NOW = datetime(2026, 12, 18, 4, 45, tzinfo=UTC)
EPOCH = int(NOW.timestamp())


@pytest.fixture
def system():
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="ap-southeast-2")

        journeys = ddb.create_table(
            TableName="test-journeys",
            KeySchema=[
                {"AttributeName": "journey_id", "KeyType": "HASH"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "journey_id", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )

        activity = ddb.create_table(
            TableName="test-activity",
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

        journey = JourneyResponse.model_validate_json(
            Path("data/scenarios/journey_normal.json").read_text()
        ).model_copy(update={"version": 1})

        repository = DynamoJourneyRepository(journeys)

        assert repository.create(
            journey,
            OWNER,
            monitor_due_at=EPOCH + 60,
            monitor_until_epoch=EPOCH + 3600,
            now_epoch=EPOCH,
        )

        service = JourneyService(
            repository,
            MagicMock(),
            clock=lambda: NOW,
        )

        service.activity_table = activity

        yield service, journey


def call(
    service,
    method,
    path,
    body=None,
    token=OWNER,
    key="demo-test",
):
    event = {
        "rawPath": path,
        "headers": {
            "Authorization": f"Bearer {token}",
            "Idempotency-Key": key,
        },
        "requestContext": {"http": {"method": method}},
    }

    if body is not None:
        event["body"] = json.dumps(body)

    response = handle_request(event, service)

    return (
        response["statusCode"],
        json.loads(response["body"]) if response["body"] else None,
    )


def test_family_sharing_privacy_and_revocation(system):
    service, journey = system
    path = f"/v1/journeys/{journey.journey_id}/share"

    status, created = call(service, "POST", path, {"expires_in_seconds": 3600})

    assert status == 201

    token = created["share_token"]

    status, shared = call(
        service,
        "GET",
        "/v1/shared/journey",
        token=token,
    )

    assert status == 200
    assert shared["read_only"] is True
    assert shared["data_mode"] == "REPLAY"
    assert "passenger_profile" not in shared
    assert all("coach" not in leg for leg in shared["legs"])

    status, _ = call(
        service,
        "GET",
        f"/v1/journeys/{journey.journey_id}",
        token=token,
    )

    assert status == 404

    revoke_path = f"{path}/{created['share_id']}"

    status, _ = call(service, "DELETE", revoke_path, token="B" * 43)

    assert status == 404

    status, _ = call(service, "DELETE", revoke_path)
    assert status == 204

    status, _ = call(
        service,
        "GET",
        "/v1/shared/journey",
        token=token,
    )

    assert status == 404


def test_feedback_idempotency_and_validation(system):
    service, journey = system
    path = f"/v1/journeys/{journey.journey_id}/feedback"

    body = {
        "type": "TRANSFER_TIME",
        "station_code": journey.connection_station,
        "duration_seconds": 690,
        "observed_at": NOW.isoformat(),
    }

    status, first = call(service, "POST", path, body)

    assert status == 202
    assert first["status"] == "PENDING_REVIEW"
    assert first["used_for_calibration"] is False

    status, repeated = call(service, "POST", path, body)

    assert status == 202
    assert repeated == first

    status, _ = call(
        service,
        "POST",
        path,
        {**body, "duration_seconds": 750},
    )

    assert status == 409

    status, _ = call(
        service,
        "POST",
        path,
        {**body, "station_code": "XXX"},
        key="wrong-station",
    )

    assert status == 400

    status, _ = call(
        service,
        "POST",
        path,
        body,
        token="B" * 43,
    )

    assert status == 404


def test_porter_api_lifecycle(system):
    service, journey = system

    path = f"/v1/journeys/{journey.journey_id}/porter-bookings"

    status, booking = call(
        service,
        "POST",
        path,
        {
            "option_id": "rescue_assistance",
            "expected_version": journey.version,
        },
    )

    assert status == 201
    assert booking["simulation"] is True
    assert booking["tracking_stage"] == "APPROACHING"

    token = booking["operator_token"]
    otp = booking["demo_otp"]
    booking_path = f"{path}/{booking['booking_id']}"
    verify_path = f"{booking_path}/verify"

    # Another passenger cannot access the booking.
    status, _ = call(service, "GET", booking_path, token="B" * 43)
    assert status == 404

    # Passenger cannot verify pickup.
    status, _ = call(service, "POST", verify_path, {"otp": otp})
    assert status == 403

    # Passenger cannot complete assistance.
    status, _ = call(service, "PATCH", booking_path, {"status": "COMPLETED"})
    assert status == 403

    # Porter cannot access the passenger's private journey.
    status, _ = call(
        service,
        "GET",
        f"/v1/journeys/{journey.journey_id}",
        token=token,
    )
    assert status == 403

    # Porter retrieval does not expose the passenger PIN.
    status, retrieved = call(service, "GET", booking_path, token=token)
    assert status == 200
    assert "demo_otp" not in retrieved
    assert "operator_token" not in retrieved
    assert "operator_hash" not in retrieved

    # Cannot verify pickup before arrival.
    status, _ = call(service, "POST", verify_path, {"otp": otp}, token=token)
    assert status == 409

    # Porter arrives at pickup.
    status, arrived = call(
        service,
        "PATCH",
        booking_path,
        {"status": "AT_PICKUP"},
        token=token,
    )
    assert status == 200
    assert arrived["tracking_stage"] == "AT_PICKUP"

    # Passenger can see the updated persisted status.
    status, passenger_view = call(service, "GET", booking_path)
    assert status == 200
    assert passenger_view["tracking_stage"] == "AT_PICKUP"

    # Only porter verifies the passenger PIN.
    status, verified = call(
        service,
        "POST",
        verify_path,
        {"otp": otp},
        token=token,
    )
    assert status == 200
    assert verified["status"] == "IN_PROGRESS"

    # Only porter can complete assistance.
    status, completed = call(
        service,
        "PATCH",
        booking_path,
        {"status": "COMPLETED"},
        token=token,
    )
    assert status == 200
    assert completed["status"] == "COMPLETED"

    # Completion and demo receipt are visible to passenger.
    status, receipt = call(service, "GET", booking_path)
    assert status == 200
    assert receipt["status"] == "COMPLETED"
    assert receipt["completed_at"] is not None
    assert receipt["demo_charge_paise"] == 15000
    assert receipt["payment_collected"] is False
