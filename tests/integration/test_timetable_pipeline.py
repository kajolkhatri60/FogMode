import csv
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.models.assessment import RiskLevel
from backend.models.decision import TimeRange
from backend.models.journey import DataMode
from backend.railway.timetable_index import TimetableIndex
from backend.services.planner import plan_connections, plan_from_timetable

HEADERS = [
    "Train No",
    "Train Name",
    "SEQ",
    "Station Code",
    "Station Name",
    "Arrival time",
    "Departure Time",
    "Distance",
    "Source Station",
    "Source Station Name",
    "Destination Station",
    "Destination Station Name",
]


class TimetablePipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "schedule.csv"
        rows = [
            [
                "001",
                "Inbound",
                "1",
                "A",
                "Alpha",
                "00:00:00",
                "10:00:00",
                "0",
                "A",
                "Alpha",
                "B",
                "Beta",
            ],
            [
                "001",
                "Inbound",
                "2",
                "B",
                "Beta",
                "10:50:00",
                "10:55:00",
                "50",
                "A",
                "Alpha",
                "B",
                "Beta",
            ],
            [
                "002",
                "Connect",
                "1",
                "B",
                "Beta",
                "00:00:00",
                "11:00:00",
                "0",
                "B",
                "Beta",
                "C",
                "Gamma",
            ],
            [
                "002",
                "Connect",
                "2",
                "C",
                "Gamma",
                "12:00:00",
                "12:05:00",
                "60",
                "B",
                "Beta",
                "C",
                "Gamma",
            ],
            [
                "003",
                "Faster arrival",
                "1",
                "B",
                "Beta",
                "00:00:00",
                "11:02:00",
                "0",
                "B",
                "Beta",
                "C",
                "Gamma",
            ],
            [
                "003",
                "Faster arrival",
                "2",
                "C",
                "Gamma",
                "11:45:00",
                "11:50:00",
                "43",
                "B",
                "Beta",
                "C",
                "Gamma",
            ],
            [
                "0004",
                "Overnight",
                "1",
                "X",
                "Xray",
                "00:00:00",
                "23:50:00",
                "0",
                "X",
                "Xray",
                "Z",
                "Zulu",
            ],
            [
                "0004",
                "Overnight",
                "2",
                "Y",
                "Yankee",
                "00:20:00",
                "00:30:00",
                "30",
                "X",
                "Xray",
                "Z",
                "Zulu",
            ],
            [
                "0004",
                "Overnight",
                "3",
                "Z",
                "Zulu",
                "01:15:00",
                "01:20:00",
                "75",
                "X",
                "Xray",
                "Z",
                "Zulu",
            ],
        ]
        with self.path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(HEADERS)
            writer.writerows(rows)
        self.index = TimetableIndex.from_csv(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_two_leg_plan_returns_api_shape_and_keeps_unknown_transfer_unknown(self):
        day = date(2026, 12, 18)
        inbound = self.index.search("A", "B", day)
        onward = self.index.search("B", "C", day)
        legs = inbound + onward
        plans = plan_connections(
            legs,
            origin="A",
            destination="C",
            earliest_departure=datetime(2026, 12, 18, 3, 30, tzinfo=UTC),
            transfer_for_station={"B": None},
            now=datetime(2026, 12, 18, 3, tzinfo=UTC),
        )
        self.assertEqual(len(plans), 2)
        self.assertTrue(
            all(p.assessment.risk_level == RiskLevel.UNKNOWN for p in plans)
        )
        self.assertTrue(all(p.ticket_availability == "UNKNOWN" for p in plans))
        payload = plans[0].model_dump(mode="json")
        self.assertEqual(payload["legs"][0]["train_number"], "001")
        self.assertEqual(
            payload["legs"][0]["interchange_snapshot"]["station_code"], "B"
        )
        self.assertIsNone(payload["assessment"]["transfer"]["estimate_seconds"])

    def test_known_transfer_filters_unachievable_connection_and_ranks_earlier_arrival(
        self,
    ):
        day = date(2026, 12, 18)
        legs = self.index.search("A", "B", day) + self.index.search("B", "C", day)
        plans = plan_connections(
            legs,
            origin="A",
            destination="C",
            earliest_departure=datetime(2026, 12, 18, 3, 30, tzinfo=UTC),
            transfer_for_station={"B": TimeRange(3, 5)},
            now=datetime(2026, 12, 18, 3, tzinfo=UTC),
        )
        self.assertEqual(len(plans), 2)
        self.assertTrue(
            all(p.assessment.risk_level == RiskLevel.CAUTION for p in plans)
        )
        self.assertEqual(plans[0].legs[1].train_number, "003")

    def test_overnight_boarding_date_resolves_origin_run_identity(self):
        # At Y, the train is on day 2; run identity must remain the origin's prior date.
        result = self.index.search("Y", "Z", date(2026, 12, 19))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].train_number, "0004")
        self.assertEqual(result[0].origin_start_date, date(2026, 12, 18))
        self.assertEqual(
            result[0].scheduled_departure.astimezone(ZoneInfo("Asia/Kolkata")).date(),
            date(2026, 12, 19),
        )

    def test_timetable_index_runs_end_to_end_through_api_search_response(self):
        response = plan_from_timetable(
            self.index,
            origin="A",
            destination="C",
            boarding_date=date(2026, 12, 18),
            earliest_departure=datetime(2026, 12, 18, 3, 30, tzinfo=UTC),
            transfer_for_station={"B": None},
            now=datetime(2026, 12, 18, 3, tzinfo=UTC),
        )
        self.assertEqual(response.data_mode, DataMode.CACHED)
        self.assertEqual(len(response.items), 2)
        self.assertTrue(
            all(
                item.assessment.risk_level == RiskLevel.UNKNOWN
                for item in response.items
            )
        )
        serialized = response.model_dump(mode="json")
        self.assertEqual(serialized["items"][0]["ticket_availability"], "UNKNOWN")

    def test_midnight_placeholder_is_not_treated_as_real_event(self):
        self.assertEqual(self.index.search("A", "A", date(2026, 12, 18)), [])

    def test_next_day_connection_within_six_hour_window(self):
        from backend.railway.preprocessing import load_schedule

        rows = load_schedule(self.path)

        rows.extend(
            [
                {
                    "Train No": "005",
                    "SEQ": "1",
                    "Station Code": "Z",
                    "Departure Time": "02:00:00",
                    "Arrival time": "00:00:00",
                },
                {
                    "Train No": "005",
                    "SEQ": "2",
                    "Station Code": "C",
                    "Departure Time": "03:10:00",
                    "Arrival time": "03:05:00",
                },
            ]
        )

        index = TimetableIndex(rows)

        result = plan_from_timetable(
            index,
            origin="X",
            destination="C",
            boarding_date=date(2026, 12, 18),
            earliest_departure=datetime(2026, 12, 18, 17, tzinfo=UTC),
            transfer_for_station={"Z": TimeRange(5, 10)},
            now=datetime(2026, 12, 18, 16, tzinfo=UTC),
        )

        self.assertEqual(len(result.items), 1)

        self.assertEqual(
            result.items[0].legs[1].origin_start_date,
            date(2026, 12, 19),
        )

        self.assertEqual(
            result.items[0].assessment.risk_level,
            RiskLevel.CAUTION,
        )

    def test_direct_service_not_returned_as_connection(self):
        day = date(2026, 12, 18)

        result = plan_connections(
            self.index.search("A", "B", day),
            origin="A",
            destination="B",
            earliest_departure=datetime(2026, 12, 18, 3, tzinfo=UTC),
            transfer_for_station={},
            now=datetime(2026, 12, 18, 3, tzinfo=UTC),
        )

        self.assertEqual(result, [])

    def test_departure_filter_applied_before_limit(self):
        result = self.index.search(
            "B",
            "C",
            date(2026, 12, 18),
            limit=1,
            earliest_departure=datetime(2026, 12, 18, 5, 31, tzinfo=UTC),
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].train_number, "003")


if __name__ == "__main__":
    unittest.main()
