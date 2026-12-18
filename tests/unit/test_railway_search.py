from datetime import UTC, date, datetime

import pytest

from backend.railway.search import normalize_schedule_search

TRAVEL_DATE = date(2026, 12, 18)


def make_row(
    number="22436",
    departure_day=1,
    arrival_day=1,
    departure_time="06:00",
    arrival_time="10:08",
):
    return {
        "train": {
            "number": number,
            "name": "Test Express",
        },
        "from": {
            "code": "NDLS",
            "departure": departure_time,
            "day": departure_day,
            "sequence": 1,
        },
        "to": {
            "code": "CNB",
            "arrival": arrival_time,
            "day": arrival_day,
            "sequence": 67,
        },
    }


def normalize(*rows):
    return normalize_schedule_search(
        {"trains": list(rows)},
        "NDLS",
        "CNB",
        TRAVEL_DATE,
    )


def test_normal_schedule():
    result = normalize(make_row())

    assert len(result.items) == 1
    assert result.rejected_count == 0
    assert result.partial is False

    leg = result.items[0]

    assert leg.train_number == "22436"
    assert leg.origin_start_date == TRAVEL_DATE
    assert leg.from_station == "NDLS"
    assert leg.to_station == "CNB"

    assert leg.scheduled_departure == datetime(
        2026, 12, 18, 0, 30, tzinfo=UTC
    )
    assert leg.scheduled_arrival == datetime(
        2026, 12, 18, 4, 38, tzinfo=UTC
    )


def test_overnight_journey():
    result = normalize(
        make_row(
            departure_time="23:50",
            arrival_time="03:30",
            departure_day=1,
            arrival_day=2,
        )
    )

    leg = result.items[0]

    assert leg.scheduled_departure == datetime(
        2026, 12, 18, 18, 20, tzinfo=UTC
    )
    assert leg.scheduled_arrival == datetime(
        2026, 12, 18, 22, 0, tzinfo=UTC
    )


def test_boarding_on_second_day():
    result = normalize(
        make_row(departure_day=2, arrival_day=2)
    )

    assert result.items[0].origin_start_date == date(
        2026, 12, 17
    )


def test_boarding_on_third_day():
    result = normalize(
        make_row(departure_day=3, arrival_day=3)
    )

    assert result.items[0].origin_start_date == date(
        2026, 12, 16
    )


def test_origin_date_crosses_year_boundary():
    result = normalize_schedule_search(
        {"trains": [make_row(departure_day=2, arrival_day=2)]},
        "NDLS",
        "CNB",
        date(2027, 1, 1),
    )

    assert result.items[0].origin_start_date == date(
        2026, 12, 31
    )


def test_leading_zero_train_number():
    result = normalize(make_row(number="00461"))

    assert result.items[0].train_number == "00461"


def test_no_fabricated_live_information():
    result = normalize(make_row())

    assert result.items[0].interchange_snapshot is None
    assert result.items[0].coach is None


def test_missing_station_sequences():
    row = make_row()
    del row["from"]["sequence"]
    del row["to"]["sequence"]

    result = normalize(row)

    assert result.items[0].from_stop_sequence is None
    assert result.items[0].to_stop_sequence is None


def test_empty_search_results():
    result = normalize()

    assert result.items == ()
    assert result.rejected_count == 0
    assert result.partial is False


def test_partially_corrupted_response():
    result = normalize(make_row(), {}, None)

    assert len(result.items) == 1
    assert result.rejected_count == 2
    assert result.partial is True


def test_all_records_corrupted():
    result = normalize({}, None)

    assert result.items == ()
    assert result.rejected_count == 2
    assert result.partial is True


def test_results_sorted_by_departure():
    late = make_row(
        number="12919",
        departure_time="16:00",
        arrival_time="20:00",
    )

    early = make_row(number="22436")

    result = normalize(late, early)

    assert [leg.train_number for leg in result.items] == [
        "22436",
        "12919",
    ]


@pytest.mark.parametrize(
    "invalid_day",
    [0, -1, None, "2", True, 1.5],
)
def test_invalid_departure_day(invalid_day):
    result = normalize(
        make_row(departure_day=invalid_day)
    )

    assert result.items == ()
    assert result.rejected_count == 1


@pytest.mark.parametrize(
    "invalid_clock",
    [None, 600, "", "25:00", "12:99", "6:00"],
)
def test_invalid_departure_clock(invalid_clock):
    result = normalize(
        make_row(departure_time=invalid_clock)
    )

    assert result.items == ()
    assert result.rejected_count == 1


def test_arrival_day_before_departure_day():
    result = normalize(
        make_row(departure_day=2, arrival_day=1)
    )

    assert result.rejected_count == 1


def test_arrival_time_before_departure_time():
    result = normalize(
        make_row(
            departure_time="18:00",
            arrival_time="10:00",
        )
    )

    assert result.rejected_count == 1


def test_wrong_departure_station():
    row = make_row()
    row["from"]["code"] = "BCT"

    assert normalize(row).rejected_count == 1


def test_wrong_arrival_station():
    row = make_row()
    row["to"]["code"] = "LKO"

    assert normalize(row).rejected_count == 1


def test_reversed_station_sequences():
    row = make_row()
    row["from"]["sequence"] = 80

    assert normalize(row).rejected_count == 1


@pytest.mark.parametrize("sequence", [-1, "10", True])
def test_invalid_station_sequence(sequence):
    row = make_row()
    row["from"]["sequence"] = sequence

    assert normalize(row).rejected_count == 1


@pytest.mark.parametrize("payload", [None, [], "invalid"])
def test_invalid_response_object(payload):
    with pytest.raises(TypeError):
        normalize_schedule_search(
            payload, "NDLS", "CNB", TRAVEL_DATE
        )


@pytest.mark.parametrize(
    "payload",
    [{}, {"trains": None}, {"trains": {}}],
)
def test_invalid_trains_collection(payload):
    with pytest.raises(TypeError):
        normalize_schedule_search(
            payload, "NDLS", "CNB", TRAVEL_DATE
        )


@pytest.mark.parametrize("station", ["ndls", "", "NDLS@"])
def test_invalid_station_code(station):
    with pytest.raises(ValueError):
        normalize_schedule_search(
            {"trains": []}, station, "CNB", TRAVEL_DATE
        )


def test_same_departure_and_arrival_station():
    with pytest.raises(ValueError):
        normalize_schedule_search(
            {"trains": []}, "NDLS", "NDLS", TRAVEL_DATE
        )


def test_invalid_travel_date():
    with pytest.raises(ValueError):
        normalize_schedule_search(
            {"trains": []}, "NDLS", "CNB", "2026-12-18"
        )
