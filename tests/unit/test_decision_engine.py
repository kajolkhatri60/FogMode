import unittest
from datetime import date, datetime, timedelta, timezone

from backend.models.assessment import (Assessment, AssessmentMethod, EvidenceQuality,
    RecommendedAction, RiskLevel, TransferBasis)
from backend.models.decision import TimeRange
from backend.models.railway import Freshness, TimingProvenance, TrainSnapshot, TrainStatus
from backend.models.journey import EvidenceMode
from backend.models.rescue import Availability, Feasibility, RescueKind
from backend.navigation.dijkstra import Edge, shortest_route
from backend.navigation.station_graph import build_candidate_graph, route_station_graph
from backend.risk_engine.alerts import evaluate_alert
from backend.risk_engine.assessment import assess_connection, assess_snapshots
from backend.services.decisions import (RescueOption, estimate_for_passenger, estimate_transfer,
    last_safe_decision, rank_rescue_options)
from backend.models.passenger import PassengerProfile, Mobility, Luggage, StationFamiliarity


NOW = datetime(2026, 12, 18, 10, tzinfo=timezone.utc)


def snapshot(train, *, status=TrainStatus.RUNNING, arrival=None, departure=None,
             actual_arrival=None, actual_departure=None, provenance=TimingProvenance.PREDICTED,
             updated=NOW, freshness=Freshness.FRESH, source="RAILRADAR"):
    return TrainSnapshot(train_number=train, origin_start_date=date(2026, 12, 18), station_code="KYN",
        stop_sequence=4, expected_arrival=arrival, expected_departure=departure,
        actual_arrival=actual_arrival, actual_departure=actual_departure,
        status=status, timing_provenance=provenance, source=source,
        source_updated_at=updated, fetched_at=NOW, freshness=freshness)


class SharedModelAndRiskTests(unittest.TestCase):
    def test_api_assessment_shape_and_units(self):
        inbound = snapshot("001", arrival=NOW + timedelta(minutes=30))
        outbound = snapshot("002", departure=NOW + timedelta(minutes=60))
        result = assess_connection(inbound, outbound, transfer=TimeRange(5, 10), now=NOW,
            arrival_uncertainty_seconds=60, departure_uncertainty_seconds=60, transfer_basis=TransferBasis.GUIDED)
        self.assertIsInstance(result, Assessment)
        payload = result.model_dump(mode="json")
        self.assertEqual(payload["method"], "INTERVAL")
        self.assertIn("risk_level", payload)
        self.assertIn("buffer_range_seconds", payload)
        self.assertNotIn("status", payload)
        self.assertEqual(payload["miss_probability"], None)
        self.assertEqual(payload["transfer"]["basis"], "GUIDED")

    def test_missing_uncertainty_caps_risk_at_caution(self):
        a = snapshot("001", arrival=NOW + timedelta(minutes=10))
        d = snapshot("002", departure=NOW + timedelta(minutes=90))
        result = assess_snapshots(a, d, transfer=TimeRange(5, 10), now=NOW)
        self.assertEqual(result.risk_level, "CAUTION")
        self.assertIsNone(result.miss_probability)
        self.assertEqual(result.recommended_action, "REVIEW_RESCUE")

    def test_missing_time_or_transfer_is_unknown(self):
        a = snapshot("001")
        d = snapshot("002", departure=NOW + timedelta(minutes=30))
        self.assertEqual(assess_snapshots(a, d, transfer=TimeRange(3, 6), now=NOW).risk_level, "UNKNOWN")
        a = snapshot("001", arrival=NOW + timedelta(minutes=10))
        self.assertEqual(assess_snapshots(a, d, transfer=None, now=NOW).risk_level, "UNKNOWN")

    def test_departure_before_arrival_is_infeasible_even_when_transfer_is_unknown(self):
        a = snapshot("001", arrival=NOW + timedelta(minutes=40))
        d = snapshot("002", departure=NOW + timedelta(minutes=30))
        result = assess_snapshots(a, d, transfer=None, now=NOW)
        self.assertEqual(result.risk_level, "LIKELY_INFEASIBLE")
        self.assertEqual(result.available_seconds, -600)

    def test_stale_and_future_observations_are_unknown(self):
        a = snapshot("001", arrival=NOW + timedelta(minutes=20), updated=NOW - timedelta(minutes=11))
        d = snapshot("002", departure=NOW + timedelta(minutes=60))
        self.assertEqual(assess_snapshots(a, d, transfer=TimeRange(2, 5), now=NOW).risk_level, "UNKNOWN")
        future = snapshot("001", arrival=NOW + timedelta(minutes=20), updated=NOW + timedelta(minutes=5))
        self.assertEqual(assess_snapshots(future, d, transfer=TimeRange(2, 5), now=NOW).risk_level, "UNKNOWN")

    def test_cancellation_and_departed_connection_override_positive_buffer(self):
        a = snapshot("001", status=TrainStatus.RUNNING, arrival=NOW + timedelta(minutes=20))
        cancelled = snapshot("002", status=TrainStatus.CANCELLED, departure=NOW + timedelta(minutes=70))
        departed = snapshot("002", status=TrainStatus.DEPARTED, departure=NOW - timedelta(minutes=1),
                            actual_departure=NOW - timedelta(minutes=1))
        for out in (cancelled, departed):
            result = assess_snapshots(a, out, transfer=TimeRange(2, 5), now=NOW,
                arrival_uncertainty_seconds=30, departure_uncertainty_seconds=30)
            self.assertEqual(result.risk_level, "LIKELY_INFEASIBLE")
            self.assertEqual(result.recommended_action, "CHECK_PLAN_B")

    def test_expected_time_in_past_without_actual_event_is_unknown(self):
        a = snapshot("001", arrival=NOW - timedelta(minutes=2))
        d = snapshot("002", departure=NOW + timedelta(minutes=30))
        self.assertEqual(assess_snapshots(a, d, transfer=TimeRange(2, 5), now=NOW).risk_level, "UNKNOWN")

    def test_timetable_data_is_limited_never_normal(self):
        a = snapshot("001", status=TrainStatus.SCHEDULED, arrival=NOW + timedelta(minutes=20),
                     provenance=TimingProvenance.SCHEDULED, updated=None, freshness=Freshness.UNKNOWN, source="TIMETABLE")
        d = snapshot("002", status=TrainStatus.SCHEDULED, departure=NOW + timedelta(minutes=90),
                     provenance=TimingProvenance.SCHEDULED, updated=None, freshness=Freshness.UNKNOWN, source="TIMETABLE")
        result = assess_snapshots(a, d, transfer=TimeRange(2, 5), now=NOW,
            data_mode=EvidenceMode.TIMETABLE, arrival_uncertainty_seconds=0, departure_uncertainty_seconds=0)
        self.assertEqual(result.risk_level, "CAUTION")
        self.assertEqual(result.evidence_quality, "LIMITED")

    def test_cached_data_is_never_classified_normal(self):
        a = snapshot("001", arrival=NOW + timedelta(minutes=20))
        d = snapshot("002", departure=NOW + timedelta(minutes=60))
        result = assess_snapshots(a, d, transfer=TimeRange(1, 2), now=NOW, data_mode="CACHED",
            arrival_uncertainty_seconds=0, departure_uncertainty_seconds=0)
        self.assertEqual(result.risk_level, "CAUTION")
        self.assertEqual(result.evidence_quality, "LIMITED")

    def test_unknown_timing_provenance_is_unknown(self):
        a = snapshot("001", arrival=NOW + timedelta(minutes=20), provenance=TimingProvenance.UNKNOWN)
        d = snapshot("002", departure=NOW + timedelta(minutes=60))
        self.assertEqual(assess_snapshots(a, d, transfer=TimeRange(1, 2), now=NOW).risk_level, "UNKNOWN")

    def test_timezone_naive_snapshot_rejected(self):
        with self.assertRaises(ValueError):
            snapshot("001", arrival=datetime(2026, 12, 18, 10))

    def test_alert_dedupes_same_state_and_escalates(self):
        safe = Assessment(assessment_id="a1", evaluated_at=NOW, method=AssessmentMethod.INTERVAL,
            risk_level=RiskLevel.NORMAL, evidence_quality=EvidenceQuality.SUFFICIENT,
            recommended_action=RecommendedAction.NONE)
        risk = Assessment(assessment_id="a2", evaluated_at=NOW, method=AssessmentMethod.INTERVAL,
            risk_level=RiskLevel.CAUTION, evidence_quality=EvidenceQuality.LIMITED,
            recommended_action=RecommendedAction.REVIEW_RESCUE)
        self.assertFalse(evaluate_alert(safe, previous_state="NORMAL").send)
        self.assertTrue(evaluate_alert(risk, previous_state="NORMAL").send)


class RescueAndGraphTests(unittest.TestCase):
    def test_unknown_route_does_not_invent_transfer_time_or_deadline(self):
        self.assertIsNone(estimate_transfer(route_minutes=None))
        self.assertIsNone(last_safe_decision(NOW, None))

    def test_passenger_preferences_map_to_transfer_estimate(self):
        profile = PassengerProfile(mobility=Mobility.SLOW_WALKING, luggage=Luggage.HEAVY,
                                   station_familiarity=StationFamiliarity.FIRST_VISIT)
        estimate = estimate_for_passenger(8, profile)
        self.assertIsNotNone(estimate)
        self.assertGreater(estimate.high_minutes, estimate.low_minutes)
        chair = PassengerProfile(mobility=Mobility.WHEELCHAIR)
        self.assertIsNone(estimate_for_passenger(8, chair, route_accessible=None))
        self.assertIsNotNone(estimate_for_passenger(8, chair, route_accessible=True))

    def test_rescue_needs_timing_and_availability_evidence(self):
        response = rank_rescue_options(arrival=NOW, departure=NOW + timedelta(minutes=30), now=NOW,
            journey_version=2, assessment_id="a1", options=[
                RescueOption("guided", TimeRange(5, 8)),
                RescueOption("porter", TimeRange(3, 6), RescueKind.PORTER, Availability.UNKNOWN),
                RescueOption("unknown_route", None)],
            arrival_uncertainty_seconds=30, departure_uncertainty_seconds=30)
        self.assertEqual(response.recommended_option_id, "guided")
        by_id = {o.option_id: o for o in response.options}
        self.assertEqual(by_id["porter"].feasibility, Feasibility.UNCERTAIN)
        self.assertEqual(by_id["unknown_route"].buffer_seconds, None)

    def test_rescue_does_not_recommend_positive_point_buffer_without_uncertainty(self):
        response = rank_rescue_options(arrival=NOW, departure=NOW + timedelta(hours=1), now=NOW,
            journey_version=1, assessment_id="a2", options=[RescueOption("walk", TimeRange(5, 10))])
        self.assertIsNone(response.recommended_option_id)
        self.assertEqual(response.options[0].feasibility, Feasibility.UNCERTAIN)

    def test_porter_with_implicit_not_required_availability_is_not_recommended(self):
        response = rank_rescue_options(arrival=NOW, departure=NOW + timedelta(minutes=30), now=NOW,
            journey_version=1, assessment_id="a3", options=[RescueOption("porter", TimeRange(2, 5), RescueKind.PORTER)],
            arrival_uncertainty_seconds=30, departure_uncertainty_seconds=30)
        self.assertIsNone(response.recommended_option_id)
        self.assertEqual(response.options[0].feasibility, Feasibility.UNCERTAIN)

    def test_dijkstra_filters_unverified_and_accessibility_unknown_edges(self):
        graph = {"a": [Edge("b", 1, 10, verified=False), Edge("c", 3, 30, accessible=True)],
                 "c": [Edge("b", 2, 20, accessible=True)]}
        self.assertEqual(shortest_route(graph, "a", "b").nodes, ["a", "c", "b"])
        self.assertIsNone(shortest_route(graph, "a", "b", wheelchair=True, closed_edges={("c", "b")}))
        unknown_access = {"a": [Edge("b", 1, 10, accessible=None)]}
        self.assertIsNone(shortest_route(unknown_access, "a", "b", wheelchair=True))

    def test_osm_conversion_keeps_candidate_edges_unverified_and_does_not_connect_platforms(self):
        geo = {"timestamp": "2026-12-17T00:00:00Z", "features": [
            {"type": "Feature", "id": "way/1", "properties": {"highway": "footway", "layer": "1"},
             "geometry": {"type": "LineString", "coordinates": [[73.0, 19.0], [73.001, 19.0]]}},
            {"type": "Feature", "id": "way/2", "properties": {"highway": "steps"},
             "geometry": {"type": "LineString", "coordinates": [[73.001, 19.0], [73.002, 19.0]]}},
            {"type": "Feature", "id": "way/p", "properties": {"railway": "platform", "ref": "1"},
             "geometry": {"type": "Polygon", "coordinates": [[[73, 19], [73, 19.001], [73.001, 19.001], [73, 19]]]}}]}
        asset = build_candidate_graph(geo)
        self.assertEqual(asset["verification_status"], "UNVERIFIED")
        self.assertEqual(len(asset["platforms"]), 1)
        self.assertTrue(all(not e["verified"] for e in asset["edges"]))
        first, last = asset["nodes"][0]["node_id"], asset["nodes"][-1]["node_id"]
        self.assertIsNone(route_station_graph(asset, first, last))


if __name__ == "__main__":
    unittest.main()
