from datetime import datetime, timedelta

from backend.railway.timetable_index import IST, TimetableIndex
from backend.services.timetable_service import search_timetable


def make_index():
    trains = [
        ("10001", "AAA", "09:00", "KYN", "10:00"),
        ("10002", "KYN", "10:05", "BBB", "11:00"),
        ("10003", "KYN", "10:45", "BBB", "12:00"),
    ]

    rows = []

    for number, origin, departure, destination, arrival in trains:
        rows.extend(
            [
                {
                    "Train No": number,
                    "Station Code": origin,
                    "Station Name": origin,
                    "SEQ": "1",
                    "Arrival time": "",
                    "Departure Time": departure,
                },
                {
                    "Train No": number,
                    "Station Code": destination,
                    "Station Name": destination,
                    "SEQ": "2",
                    "Arrival time": arrival,
                    "Departure Time": "",
                },
            ]
        )

    return TimetableIndex(rows)


def booked_query():
    day = (datetime.now(IST).date() + timedelta(days=1)).isoformat()

    return {
        "from": "AAA",
        "to": "BBB",
        "connection_station": "KYN",
        "date": day,
        "outbound_date": day,
        "inbound_train": "10001",
        "outbound_train": "10002",
        "search_type": "BOOKED",
        "data_mode": "CACHED",
    }


def test_booked_search_retains_exact_risky_connection(monkeypatch):
    index = make_index()

    monkeypatch.setattr(
        "backend.services.timetable_service.get_timetable",
        lambda mode: index,
    )

    result = search_timetable(
        booked_query(),
        connections=True,
    )

    assert result["search_type"] == "BOOKED"
    assert result["source"] == "OFFLINE_TIMETABLE"
    assert len(result["items"]) == 1

    item = result["items"][0]

    assert item["legs"][0]["train_number"] == "10001"
    assert item["legs"][1]["train_number"] == "10002"
    assert item["connection_station"] == "KYN"

    assert item["assessment"]["available_seconds"] == 300

    assert result["ticket_availability_verified"] is False


def test_booked_search_does_not_substitute_missing_train(monkeypatch):
    index = make_index()

    monkeypatch.setattr(
        "backend.services.timetable_service.get_timetable",
        lambda mode: index,
    )

    query = booked_query()
    query["outbound_train"] = "99999"

    result = search_timetable(
        query,
        connections=True,
    )

    assert result["items"] == []


def test_booked_search_preserves_passenger_preferences(monkeypatch):
    index = make_index()

    monkeypatch.setattr(
        "backend.services.timetable_service.get_timetable",
        lambda mode: index,
    )

    query = booked_query()
    query["mobility"] = "WHEELCHAIR"
    query["avoid_stairs"] = "true"

    result = search_timetable(
        query,
        connections=True,
    )

    assessment = result["items"][0]["assessment"]

    assert assessment["miss_probability"] is None
    assert assessment["transfer"]["estimate_seconds"] is None
