"""Tests for timetable-backed journey creation and monitoring."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from backend.models.assessment import RiskLevel
from backend.models.journey import CreateJourneyRequest, DataMode
from backend.railway.timetable_index import TimetableIndex
from backend.repositories.journey import DueJourneyPage, JourneyLease
from backend.services.journey import JourneyService
from backend.services.live_resolver import CompositeJourneyResolver
from backend.services.monitor_worker import JourneyMonitorWorker
from backend.services.replay_resolver import InvalidConnectionError
from backend.services.timetable_resolver import resolve_timetable_journey

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)

OWNER = "A" * 43


@pytest.fixture
def index(monkeypatch):
    rows = [
        {
            "Train No": "11001",
            "Station Code": "AAA",
            "Station Name": "Origin",
            "SEQ": "1",
            "Arrival time": "",
            "Departure Time": "22:00",
        },
        {
            "Train No": "11001",
            "Station Code": "KYN",
            "Station Name": "Kalyan",
            "SEQ": "2",
            "Arrival time": "01:00",
            "Departure Time": "01:05",
        },
        {
            "Train No": "11002",
            "Station Code": "KYN",
            "Station Name": "Kalyan",
            "SEQ": "1",
            "Arrival time": "",
            "Departure Time": "02:00",
        },
        {
            "Train No": "11002",
            "Station Code": "BBB",
            "Station Name": "Destination",
            "SEQ": "2",
            "Arrival time": "04:00",
            "Departure Time": "",
        },
    ]

    timetable = TimetableIndex(rows)

    monkeypatch.setattr(
        "backend.services.timetable_resolver.get_timetable",
        lambda _mode: timetable,
    )

    return timetable


@pytest.fixture
def payload():
    return {
        "legs": [
            {
                "train_number": "11001",
                "origin_start_date": "2026-12-18",
                "from_station": "AAA",
                "to_station": "KYN",
                "from_stop_sequence": 1,
                "to_stop_sequence": 2,
                "coach": "B2",
            },
            {
                "train_number": "11002",
                "origin_start_date": "2026-12-19",
                "from_station": "KYN",
                "to_station": "BBB",
                "from_stop_sequence": 1,
                "to_stop_sequence": 2,
                "coach": "B3",
            },
        ],
        "connection_station": "KYN",
        "passenger_profile": {
            "mobility": "STANDARD",
            "luggage": "NONE",
            "station_familiarity": "FAMILIAR",
            "party_size": 1,
            "avoid_stairs": False,
        },
        "data_mode": "TIMETABLE",
    }


def test_exact_run_resolution(index):
    leg = index.resolve_run_leg(
        train_number="11001",
        origin_start_date=NOW.date(),
        from_station="AAA",
        to_station="KYN",
        from_stop_sequence=1,
        to_stop_sequence=2,
    )

    assert leg is not None
    assert leg.origin_start_date == NOW.date()

    assert leg.scheduled_arrival == datetime(2026, 12, 18, 19, 30, tzinfo=UTC)


def test_creates_timetable_backed_journey(index, payload):
    request = CreateJourneyRequest.model_validate(payload)

    journey = resolve_timetable_journey(request, "j_timetable", NOW)

    assert journey.data_mode == DataMode.CACHED
    assert journey.version == 1
    assert journey.assessment.risk_level == RiskLevel.CAUTION
    assert journey.assessment.miss_probability is None

    for leg in journey.legs:
        snapshot = leg.interchange_snapshot

        assert snapshot is not None
        assert snapshot.source == "TIMETABLE"
        assert snapshot.expected_arrival is None
        assert snapshot.expected_departure is None
        assert snapshot.platform is None

    reason_codes = {reason.code for reason in journey.assessment.reasons}

    assert "SERVICE_DAYS_UNVERIFIED" in reason_codes

    assert journey.next_evaluation_at == (
        journey.legs[1].scheduled_departure - timedelta(hours=2)
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("train_number", "99999"),
        ("from_station", "ZZZ"),
        ("from_stop_sequence", 0),
        ("to_stop_sequence", 3),
        ("from_stop_sequence", None),
        ("to_stop_sequence", None),
    ],
)
def test_rejects_unknown_timetable_leg(index, payload, field, value):
    payload["legs"][0][field] = value

    request = CreateJourneyRequest.model_validate(payload)

    with pytest.raises(InvalidConnectionError):
        resolve_timetable_journey(request, "j_invalid", NOW)


def test_rejects_passed_connection(index, payload):
    request = CreateJourneyRequest.model_validate(payload)

    with pytest.raises(InvalidConnectionError):
        resolve_timetable_journey(
            request,
            "j_passed",
            NOW + timedelta(days=2),
        )


def test_rejects_monitoring_too_far_ahead(index, payload):
    request = CreateJourneyRequest.model_validate(payload)

    with pytest.raises(InvalidConnectionError):
        resolve_timetable_journey(
            request,
            "j_future",
            NOW - timedelta(days=8),
        )


def test_rejects_departure_before_arrival(index, payload):
    payload["legs"][1]["origin_start_date"] = "2026-12-18"

    request = CreateJourneyRequest.model_validate(payload)

    with pytest.raises(InvalidConnectionError):
        resolve_timetable_journey(request, "j_invalid_connection", NOW)


def test_accessible_route_not_fabricated(index, payload):
    payload["passenger_profile"]["mobility"] = "WHEELCHAIR"
    payload["passenger_profile"]["avoid_stairs"] = True

    request = CreateJourneyRequest.model_validate(payload)

    journey = resolve_timetable_journey(request, "j_accessibility", NOW)

    assert journey.assessment.transfer.estimate_seconds is None
    assert journey.assessment.miss_probability is None
    assert journey.assessment.risk_level == RiskLevel.UNKNOWN


def test_timetable_creation_consumes_no_provider_calls(index, payload):
    replay = MagicMock()
    refresh = MagicMock()

    resolver = CompositeJourneyResolver(
        replay_resolver=replay,
        refresh_service=refresh,
        live_enabled=True,
    )

    request = CreateJourneyRequest.model_validate(payload)

    journey = resolver(request, "j_guarded", NOW)

    assert journey.data_mode == DataMode.CACHED

    refresh.get_evidence.assert_not_called()
    replay.assert_not_called()


def test_persistence_uses_future_monitoring_window(index, payload):
    repository = MagicMock()

    repository.get_creation_replay.return_value = None
    repository.create.return_value = True

    resolver = CompositeJourneyResolver(
        replay_resolver=MagicMock(),
        live_enabled=False,
    )

    service = JourneyService(
        repository=repository,
        resolver=resolver,
        clock=lambda: NOW,
    )

    request = CreateJourneyRequest.model_validate(payload)

    journey = service.create(
        request,
        OWNER,
        "timetable-test",
    )

    assert journey.data_mode == DataMode.CACHED

    args = repository.create.call_args.kwargs

    assert args["monitor_due_at"] == int(journey.next_evaluation_at.timestamp())

    assert (
        args["monitor_until_epoch"]
        == int(journey.legs[1].scheduled_departure.timestamp()) + 1800
    )


def test_monitor_retains_timetable_with_live_disabled(index, payload):
    request = CreateJourneyRequest.model_validate(payload)

    journey = resolve_timetable_journey(request, "j_monitor_timetable", NOW)

    evaluation = journey.next_evaluation_at
    assert evaluation is not None

    epoch = int(evaluation.timestamp())

    repository = MagicMock()

    repository.query_due_page.return_value = DueJourneyPage(
        journey_ids=(journey.journey_id,),
        next_key=None,
    )

    repository.claim_due.return_value = JourneyLease(
        lease_id="lease-test",
        journey=journey,
        expires_at_epoch=epoch + 60,
        monitor_until_epoch=int(journey.legs[1].scheduled_departure.timestamp()) + 1800,
    )

    repository.complete_monitor.return_value = True

    refresh = MagicMock()

    resolver = CompositeJourneyResolver(
        replay_resolver=MagicMock(),
        refresh_service=refresh,
        live_enabled=False,
    )

    worker = JourneyMonitorWorker(
        journey_repo=repository,
        resolver=resolver,
        shard_count=1,
        clock=lambda: evaluation,
    )

    summary = worker.run_once(max_journeys=1)

    assert summary.completed == 1

    updated = repository.complete_monitor.call_args.args[1]

    assert updated.data_mode == DataMode.CACHED
    assert updated.version == 2
    assert updated.assessment.miss_probability is None

    for leg in updated.legs:
        assert leg.interchange_snapshot.source == "TIMETABLE"

    refresh.get_evidence.assert_not_called()
