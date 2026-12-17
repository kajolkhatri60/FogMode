import unittest
from datetime import datetime, timedelta, timezone

from backend.models.decision import ConnectionInput, RiskAssessment, TimeRange
from backend.navigation.dijkstra import Edge, shortest_route
from backend.risk_engine.alerts import evaluate_alert
from backend.risk_engine.assessment import assess_connection
from backend.services.decisions import RescueOption, estimate_transfer, last_safe_decision, rank_rescue_options
from backend.services.planner import ScheduledLeg, plan_connections


class RiskTests(unittest.TestCase):
    def test_interval_assessment_and_no_uncalibrated_probability(self):
        start = datetime(2026, 12, 18, 10, tzinfo=timezone.utc)
        result = assess_connection(ConnectionInput(start, start + timedelta(minutes=20), TimeRange(5, 10), 2, 1))
        self.assertEqual(result.status, "SAFE")
        self.assertEqual(result.buffer_low_minutes, 7)
        self.assertIsNone(result.risk_probability)

    def test_missing_time_is_unknown(self):
        result = assess_connection(ConnectionInput(None, None, TimeRange(5, 8)))
        self.assertEqual(result.status, "UNKNOWN")

    def test_missing_timing_uncertainty_never_claims_safe(self):
        start = datetime(2026, 12, 18, 10, tzinfo=timezone.utc)
        result = assess_connection(ConnectionInput(start, start + timedelta(minutes=60), TimeRange(5, 10)))
        self.assertEqual(result.status, "AT_RISK")
        self.assertIsNone(result.risk_probability)

    def test_overnight_uses_dated_instants(self):
        a = datetime(2026, 12, 18, 23, 55, tzinfo=timezone.utc)
        d = datetime(2026, 12, 19, 0, 20, tzinfo=timezone.utc)
        self.assertEqual(assess_connection(ConnectionInput(a, d, TimeRange(5, 10), 0, 0)).available_minutes, 25)

    def test_alert_dedupes_same_state_and_escalates(self):
        safe = RiskAssessment("SAFE", 5, 9, None, "MODERATE")
        risk = RiskAssessment("AT_RISK", -2, 4, None, "LOW")
        self.assertFalse(evaluate_alert(safe, previous_state="SAFE").send)
        self.assertTrue(evaluate_alert(risk, previous_state="SAFE").send)


class TransferAndRoutingTests(unittest.TestCase):
    def test_transfer_personalization_and_deadline(self):
        estimate = estimate_transfer(route_minutes=8, profile="slow", luggage=True)
        self.assertGreater(estimate.high_minutes, estimate.low_minutes)
        depart = datetime(2026, 12, 18, 10, tzinfo=timezone.utc)
        self.assertEqual(last_safe_decision(depart, TimeRange(5, 12)), depart - timedelta(minutes=12))

    def test_dijkstra_filters_unverified_and_accessibility(self):
        graph = {"a": [Edge("b", 1, 10, verified=False), Edge("c", 3, 30, accessible=True)],
                 "c": [Edge("b", 2, 20, accessible=True)]}
        self.assertEqual(shortest_route(graph, "a", "b").nodes, ["a", "c", "b"])
        self.assertIsNone(shortest_route(graph, "a", "b", wheelchair=True, closed_edges={("c", "b")}))

    def test_rescue_requires_positive_conservative_buffer(self):
        now = datetime(2026, 12, 18, 10, tzinfo=timezone.utc)
        ranked = rank_rescue_options(arrival=now, departure=now + timedelta(minutes=15), now=now,
                                     options=[RescueOption("walk", TimeRange(8, 10)), RescueOption("porter", TimeRange(5, 9), True, now + timedelta(minutes=5), 6)])
        self.assertTrue(ranked[0]["feasible"])
        self.assertFalse(ranked[1]["feasible"])

    def test_plan_b_uses_dated_transfer_window(self):
        t = datetime(2026, 12, 18, 10, tzinfo=timezone.utc)
        legs = [ScheduledLeg("1", "A", "B", t, t + timedelta(hours=1)),
                ScheduledLeg("2", "B", "C", t + timedelta(hours=1, minutes=8), t + timedelta(hours=2)),
                ScheduledLeg("3", "B", "C", t + timedelta(hours=1, minutes=20), t + timedelta(hours=2, minutes=10))]
        result = plan_connections(legs, origin="A", destination="C", earliest_departure=t,
                                  transfer_for_station={"B": TimeRange(5, 10)})
        self.assertEqual(result[0][-1].train_number, "3")


if __name__ == "__main__":
    unittest.main()
