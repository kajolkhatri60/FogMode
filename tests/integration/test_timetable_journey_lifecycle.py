"""Search, create, persist and retrieve timetable-backed journeys."""

import gzip
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import boto3
from moto import mock_aws

from backend.handlers.journey_api import handle_request
from backend.models.dashboard import JourneyResponse
from backend.models.journey import JourneyLegInput
from backend.repositories.journey import DynamoJourneyRepository
from backend.services.journey import JourneyService
from backend.services.live_resolver import CompositeJourneyResolver

OWNER = "A" * 43
OTHER_OWNER = "B" * 43

PROFILE = {
    "mobility": "STANDARD",
    "luggage": "LIGHT",
    "station_familiarity": "FAMILIAR",
    "party_size": 1,
    "avoid_stairs": False,
}


def write_test_timetable(path):
    """Small isolated test fixture, never used as production data."""

    services = [
        ("99101", "TSTA", 1, "", "10:00:00"),
        ("99101", "TSTB", 2, "11:00:00", ""),
        ("99102", "TSTB", 1, "", "12:00:00"),
        ("99102", "TSTC", 2, "13:30:00", ""),
    ]

    with gzip.open(path, "wt", encoding="utf-8") as stream:
        for number, station, sequence, arrival, departure in services:
            stream.write(
                json.dumps(
                    {
                        "Train No": number,
                        "Train Name": f"Test service {number}",
                        "Station Code": station,
                        "Station Name": station,
                        "SEQ": str(sequence),
                        "Arrival time": arrival,
                        "Departure Time": departure,
                    }
                )
                + "\n"
            )


def call(
    service,
    method,
    path,
    *,
    body=None,
    query=None,
    token=OWNER,
    key="timetable-lifecycle-test",
):
    event = {
        "version": "2.0",
        "rawPath": path,
        "headers": {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Idempotency-Key": key,
        },
        "requestContext": {
            "http": {"method": method},
        },
        "queryStringParameters": query,
        "isBase64Encoded": False,
    }

    if body is not None:
        event["body"] = json.dumps(body)

    response = handle_request(event, service)

    result = json.loads(response["body"]) if response.get("body") else None

    return response["statusCode"], result


def test_timetable_search_create_persist_and_retrieve(
    tmp_path,
    monkeypatch,
):
    real_dataset = os.environ.get("FOGMODE_TEST_REAL_TIMETABLE")

    if real_dataset:
        timetable = Path(real_dataset).resolve()
        assert timetable.is_file()

        origin = "KYN"
        destination = "PUNE"
    else:
        timetable = tmp_path / "schedule.jsonl.gz"
        write_test_timetable(timetable)

        origin = "TSTA"
        destination = "TSTC"

    monkeypatch.setenv(
        "FOGMODE_TIMETABLE_PATH",
        str(timetable),
    )

    now = datetime.now(UTC)

    travel_date = now.astimezone(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)

    with mock_aws():
        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-southeast-2",
        )

        table = dynamodb.create_table(
            TableName="test-timetable-journey-lifecycle",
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

        replay_resolver = Mock()
        refresh_service = Mock()

        resolver = CompositeJourneyResolver(
            replay_resolver=replay_resolver,
            refresh_service=refresh_service,
            live_enabled=False,
        )

        service = JourneyService(
            repository=repository,
            resolver=resolver,
            clock=lambda: now,
        )

        status, search = call(
            service,
            "GET",
            "/v1/journeys/search",
            query={
                "from": origin,
                "to": destination,
                "date": travel_date.isoformat(),
                "data_mode": "CACHED",
                "limit": "5",
                "mobility": PROFILE["mobility"],
                "luggage": PROFILE["luggage"],
                "station_familiarity": PROFILE["station_familiarity"],
                "party_size": "1",
                "avoid_stairs": "false",
            },
        )

        assert status == 200, search
        assert search["source"] == "OFFLINE_TIMETABLE"
        assert search["data_mode"] == "CACHED"
        assert search["operating_days_verified"] is False
        assert search["ticket_availability_verified"] is False
        assert search["items"]

        candidate = search["items"][0]

        payload = {
            "legs": [
                {
                    field: leg.get(field)
                    for field in JourneyLegInput.model_fields
                    if field in leg
                }
                for leg in candidate["legs"]
            ],
            "connection_station": candidate["connection_station"],
            "passenger_profile": PROFILE,
            "data_mode": "TIMETABLE",
        }

        status, created = call(
            service,
            "POST",
            "/v1/journeys",
            body=payload,
        )

        assert status == 201, created

        journey = JourneyResponse.model_validate(created)

        assert journey.version == 1
        assert journey.status.value == "ACTIVE"
        assert journey.data_mode.value == "CACHED"
        assert journey.assessment.miss_probability is None
        assert journey.assessment.risk_level.value != "NORMAL"

        for leg in journey.legs:
            snapshot = leg.interchange_snapshot

            assert snapshot is not None
            assert snapshot.source == "TIMETABLE"
            assert snapshot.timing_provenance.value == "SCHEDULED"
            assert snapshot.platform is None

        journey_path = f"/v1/journeys/{journey.journey_id}"

        status, retrieved = call(
            service,
            "GET",
            journey_path,
        )

        assert status == 200
        assert retrieved == created

        status, repeated = call(
            service,
            "POST",
            "/v1/journeys",
            body=payload,
        )

        assert status == 201
        assert repeated == created
        assert table.scan()["Count"] == 1

        stored = table.get_item(
            Key={"journey_id": journey.journey_id},
            ConsistentRead=True,
        )["Item"]

        assert journey.next_evaluation_at is not None

        assert stored["monitor_due_at"] == int(journey.next_evaluation_at.timestamp())

        assert (
            stored["monitor_until_epoch"]
            == int(journey.legs[1].scheduled_departure.timestamp()) + 1800
        )

        status, _ = call(
            service,
            "GET",
            journey_path,
            token=OTHER_OWNER,
        )

        assert status == 404

        status, _ = call(
            service,
            "POST",
            "/v1/journeys",
            body={**payload, "data_mode": "CACHED"},
            key="invalid-cached-mode",
        )

        assert status == 422

        status, cancelled = call(
            service,
            "PATCH",
            journey_path,
            body={
                "status": "CANCELLED",
                "expected_version": journey.version,
            },
        )

        assert status == 200, cancelled
        assert cancelled["status"] == "CANCELLED"
        assert cancelled["version"] == 2

        replay_resolver.assert_not_called()
        refresh_service.get_evidence.assert_not_called()

        print(
            "\nPASS: timetable search, creation, persistence, "
            "idempotency, ownership, monitor scheduling "
            "and cancellation."
        )

        print(
            "Dataset:",
            "REAL TIMETABLE" if real_dataset else "TEST FIXTURE",
        )

        print(
            "Connection:",
            f"{journey.legs[0].train_number} -> {journey.legs[1].train_number}",
        )
