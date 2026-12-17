import pytest
from pydantic import ValidationError

from backend.models.journey import (
    CreateJourneyRequest,
    DataMode,
    JourneyLegInput,
)
from backend.models.passenger import Mobility, PassengerProfile


@pytest.fixture
def passenger_payload():
    return {
        "mobility": "STANDARD",
        "luggage": "HEAVY",
        "station_familiarity": "FIRST_VISIT",
        "party_size": 1,
        "avoid_stairs": False,
    }


@pytest.fixture
def journey_payload(passenger_payload):
    return {
        "legs": [
            {
                "train_number": "12919",
                "origin_start_date": "2026-12-17",
                "from_station": "AAA",
                "to_station": "KYN",
                "coach": "B2",
            },
            {
                "train_number": "12101",
                "origin_start_date": "2026-12-18",
                "from_station": "KYN",
                "to_station": "BBB",
                "coach": "B3",
            },
        ],
        "connection_station": "KYN",
        "passenger_profile": passenger_payload,
        "data_mode": "REPLAY",
    }


def test_valid_passenger_profile(passenger_payload):
    profile = PassengerProfile(**passenger_payload)

    assert profile.mobility == Mobility.STANDARD
    assert profile.party_size == 1
    assert profile.stairs_excluded is False


def test_wheelchair_automatically_excludes_stairs(passenger_payload):
    passenger_payload["mobility"] = "WHEELCHAIR"

    profile = PassengerProfile(**passenger_payload)

    assert profile.stairs_excluded is True


def test_passenger_can_explicitly_avoid_stairs(passenger_payload):
    passenger_payload["avoid_stairs"] = True

    profile = PassengerProfile(**passenger_payload)

    assert profile.stairs_excluded is True


@pytest.mark.parametrize("party_size", [0, -1, 1.5, "2", True])
def test_rejects_invalid_party_size(passenger_payload, party_size):
    passenger_payload["party_size"] = party_size

    with pytest.raises(ValidationError):
        PassengerProfile(**passenger_payload)


@pytest.mark.parametrize("field,value", [
    ("mobility", "INVALID"),
    ("luggage", "EXCESSIVE"),
    ("station_familiarity", "INVALID"),
    ("avoid_stairs", "true"),
])
def test_rejects_invalid_passenger_fields(passenger_payload, field, value):
    passenger_payload[field] = value

    with pytest.raises(ValidationError):
        PassengerProfile(**passenger_payload)


def test_rejects_unknown_passenger_field(passenger_payload):
    passenger_payload["unexpected"] = True

    with pytest.raises(ValidationError):
        PassengerProfile(**passenger_payload)


def test_valid_connecting_journey(journey_payload):
    journey = CreateJourneyRequest(**journey_payload)

    assert len(journey.legs) == 2
    assert journey.connection_station == "KYN"
    assert journey.data_mode == DataMode.REPLAY
    assert journey.legs[0].to_station == journey.legs[1].from_station


def test_default_mode_is_live(journey_payload):
    del journey_payload["data_mode"]

    journey = CreateJourneyRequest(**journey_payload)

    assert journey.data_mode == DataMode.LIVE


def test_rejects_single_leg(journey_payload):
    journey_payload["legs"].pop()

    with pytest.raises(ValidationError):
        CreateJourneyRequest(**journey_payload)


def test_rejects_three_legs(journey_payload):
    journey_payload["legs"].append(journey_payload["legs"][1].copy())

    with pytest.raises(ValidationError):
        CreateJourneyRequest(**journey_payload)


def test_rejects_inbound_station_mismatch(journey_payload):
    journey_payload["legs"][0]["to_station"] = "TNA"

    with pytest.raises(ValidationError):
        CreateJourneyRequest(**journey_payload)


def test_rejects_outbound_station_mismatch(journey_payload):
    journey_payload["legs"][1]["from_station"] = "TNA"

    with pytest.raises(ValidationError):
        CreateJourneyRequest(**journey_payload)


def test_rejects_same_train_run(journey_payload):
    journey_payload["legs"][1]["train_number"] = "12919"
    journey_payload["legs"][1]["origin_start_date"] = "2026-12-17"

    with pytest.raises(ValidationError):
        CreateJourneyRequest(**journey_payload)


def test_distinguishes_same_train_number_on_different_dates(journey_payload):
    journey_payload["legs"][1]["train_number"] = "12919"

    journey = CreateJourneyRequest(**journey_payload)

    assert (
        journey.legs[0].origin_start_date
        != journey.legs[1].origin_start_date
    )


def test_rejects_client_selected_cached_mode(journey_payload):
    journey_payload["data_mode"] = "CACHED"

    with pytest.raises(ValidationError):
        CreateJourneyRequest(**journey_payload)


def test_rejects_invalid_data_mode(journey_payload):
    journey_payload["data_mode"] = "INVALID"

    with pytest.raises(ValidationError):
        CreateJourneyRequest(**journey_payload)


def test_rejects_same_origin_and_destination(journey_payload):
    leg = journey_payload["legs"][0]
    leg["to_station"] = leg["from_station"]

    with pytest.raises(ValidationError):
        JourneyLegInput(**leg)


@pytest.mark.parametrize("start,end", [(8, 2), (8, 8)])
def test_rejects_invalid_stop_order(journey_payload, start, end):
    leg = journey_payload["legs"][0]
    leg["from_stop_sequence"] = start
    leg["to_stop_sequence"] = end

    with pytest.raises(ValidationError):
        JourneyLegInput(**leg)


def test_accepts_valid_stop_order(journey_payload):
    leg = journey_payload["legs"][0]
    leg["from_stop_sequence"] = 2
    leg["to_stop_sequence"] = 8

    result = JourneyLegInput(**leg)

    assert result.from_stop_sequence == 2
    assert result.to_stop_sequence == 8


@pytest.mark.parametrize("sequence", [-1, "2", True])
def test_rejects_invalid_stop_sequence(journey_payload, sequence):
    leg = journey_payload["legs"][0]
    leg["from_stop_sequence"] = sequence

    with pytest.raises(ValidationError):
        JourneyLegInput(**leg)


def test_coach_is_optional(journey_payload):
    del journey_payload["legs"][0]["coach"]

    journey = CreateJourneyRequest(**journey_payload)

    assert journey.legs[0].coach is None


def test_rejects_empty_coach(journey_payload):
    journey_payload["legs"][0]["coach"] = ""

    with pytest.raises(ValidationError):
        CreateJourneyRequest(**journey_payload)


def test_journey_json_round_trip(journey_payload):
    original = CreateJourneyRequest(**journey_payload)

    restored = CreateJourneyRequest.model_validate_json(
        original.model_dump_json()
    )

    assert restored == original
