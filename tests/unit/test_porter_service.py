from datetime import UTC, datetime
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from backend.models.dashboard import JourneyResponse
from backend.services.porter_service import PorterError, PorterService

NOW = datetime(2026, 12, 18, 4, 45, tzinfo=UTC)
EPOCH = int(NOW.timestamp())


@pytest.fixture
def porter():
    with mock_aws():
        table = boto3.resource(
            "dynamodb",
            region_name="ap-southeast-2",
        ).create_table(
            TableName="porter-test",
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

        yield PorterService(table)


@pytest.fixture
def journey():
    return JourneyResponse.model_validate_json(
        Path("data/scenarios/journey_normal.json").read_text()
    )


def request(porter, journey):
    return porter.request(
        journey,
        "rescue_assistance",
        journey.version,
        NOW,
    )


def test_complete_porter_workflow(porter, journey):
    booking = request(porter, journey)
    booking_id = booking["booking_id"]
    otp = booking["demo_otp"]

    assert booking["status"] == "CONFIRMED"
    assert booking["simulation"] is True

    retrieved = porter.get(journey.journey_id, booking_id, EPOCH)

    assert "demo_otp" not in retrieved
    assert "otp_hash" not in retrieved

    verified = porter.verify(journey, booking_id, otp, EPOCH)

    assert verified["status"] == "IN_PROGRESS"

    with pytest.raises(PorterError):
        porter.verify(journey, booking_id, otp, EPOCH)

    completed = porter.update_status(
        journey.journey_id,
        booking_id,
        "COMPLETED",
        EPOCH,
    )

    assert completed["status"] == "COMPLETED"


def test_expired_otp_rejected(porter, journey):
    booking = request(porter, journey)

    with pytest.raises(PorterError):
        porter.verify(
            journey,
            booking["booking_id"],
            booking["demo_otp"],
            EPOCH + 601,
        )


def test_duplicate_booking_rejected(porter, journey):
    request(porter, journey)

    with pytest.raises(PorterError):
        request(porter, journey)


def test_stale_version_rejected(porter, journey):
    with pytest.raises(PorterError):
        porter.request(
            journey,
            "rescue_assistance",
            journey.version - 1,
            NOW,
        )


def test_booking_cancellation(porter, journey):
    booking = request(porter, journey)

    cancelled = porter.update_status(
        journey.journey_id,
        booking["booking_id"],
        "CANCELLED",
        EPOCH,
    )

    assert cancelled["status"] == "CANCELLED"


def test_otp_attempt_limit(porter, journey):
    booking = request(porter, journey)

    wrong = "000000" if booking["demo_otp"] != "000000" else "111111"

    for _ in range(5):
        with pytest.raises(PorterError):
            porter.verify(
                journey,
                booking["booking_id"],
                wrong,
                EPOCH,
            )

    retrieved = porter.get(
        journey.journey_id,
        booking["booking_id"],
        EPOCH,
    )

    assert retrieved["status"] == "UNAVAILABLE"

    with pytest.raises(PorterError):
        porter.verify(
            journey,
            booking["booking_id"],
            booking["demo_otp"],
            EPOCH,
        )
