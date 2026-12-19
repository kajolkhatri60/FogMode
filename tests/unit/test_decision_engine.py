import unittest
from datetime import UTC, datetime, timedelta

from backend.models.decision import TimeRange
from backend.models.passenger import (
    Luggage,
    Mobility,
    PassengerProfile,
    StationFamiliarity,
)
from backend.models.rescue import Availability, Feasibility, RescueKind
from backend.navigation.dijkstra import Edge, shortest_route
from backend.navigation.station_graph import (
    build_candidate_graph,
    route_station_graph,
)
from backend.services.decisions import (
    RescueOption,
    estimate_for_passenger,
    estimate_transfer,
    last_safe_decision,
    rank_rescue_options,
)

NOW = datetime(2026, 12, 18, 10, tzinfo=UTC)


class RescueAndGraphTests(unittest.TestCase):
    def test_unknown_route_does_not_invent_transfer_time_or_deadline(self):
        self.assertIsNone(estimate_transfer(route_minutes=None))
        self.assertIsNone(last_safe_decision(NOW, None))

    def test_passenger_preferences_map_to_transfer_estimate(self):
        profile = PassengerProfile(
            mobility=Mobility.SLOW_WALKING,
            luggage=Luggage.HEAVY,
            station_familiarity=StationFamiliarity.FIRST_VISIT,
            party_size=1,
            avoid_stairs=False,
        )
        estimate = estimate_for_passenger(8, profile)
        self.assertIsNotNone(estimate)
        self.assertGreater(estimate.high_minutes, estimate.low_minutes)
        chair = PassengerProfile(
            mobility=Mobility.WHEELCHAIR,
            luggage=Luggage.NONE,
            station_familiarity=StationFamiliarity.UNKNOWN,
            party_size=1,
            avoid_stairs=True,
        )
        self.assertIsNone(estimate_for_passenger(8, chair, route_accessible=None))
        self.assertIsNotNone(estimate_for_passenger(8, chair, route_accessible=True))

    def test_rescue_needs_timing_and_availability_evidence(self):
        response = rank_rescue_options(
            arrival=NOW,
            departure=NOW + timedelta(minutes=30),
            now=NOW,
            journey_version=2,
            assessment_id="a1",
            options=[
                RescueOption("guided", TimeRange(5, 8)),
                RescueOption(
                    "porter", TimeRange(3, 6), RescueKind.PORTER, Availability.UNKNOWN
                ),
                RescueOption("unknown_route", None),
            ],
            arrival_uncertainty_seconds=30,
            departure_uncertainty_seconds=30,
        )
        self.assertEqual(response.recommended_option_id, "guided")
        by_id = {o.option_id: o for o in response.options}
        self.assertEqual(by_id["porter"].feasibility, Feasibility.UNCERTAIN)
        self.assertEqual(by_id["unknown_route"].buffer_seconds, None)

    def test_rescue_does_not_recommend_positive_point_buffer_without_uncertainty(self):
        response = rank_rescue_options(
            arrival=NOW,
            departure=NOW + timedelta(hours=1),
            now=NOW,
            journey_version=1,
            assessment_id="a2",
            options=[RescueOption("walk", TimeRange(5, 10))],
        )
        self.assertIsNone(response.recommended_option_id)
        self.assertEqual(response.options[0].feasibility, Feasibility.UNCERTAIN)

    def test_porter_with_implicit_not_required_availability_is_not_recommended(self):
        response = rank_rescue_options(
            arrival=NOW,
            departure=NOW + timedelta(minutes=30),
            now=NOW,
            journey_version=1,
            assessment_id="a3",
            options=[RescueOption("porter", TimeRange(2, 5), RescueKind.PORTER)],
            arrival_uncertainty_seconds=30,
            departure_uncertainty_seconds=30,
        )
        self.assertIsNone(response.recommended_option_id)
        self.assertEqual(response.options[0].feasibility, Feasibility.UNCERTAIN)

    def test_dijkstra_filters_unverified_and_accessibility_unknown_edges(self):
        graph = {
            "a": [
                Edge("b", 1, 10, verified=False),
                Edge("c", 3, 30, accessible=True, verified=True),
            ],
            "c": [Edge("b", 2, 20, accessible=True, verified=True)],
        }
        self.assertEqual(shortest_route(graph, "a", "b").nodes, ["a", "c", "b"])
        self.assertIsNone(
            shortest_route(graph, "a", "b", wheelchair=True, closed_edges={("c", "b")})
        )
        unknown_access = {"a": [Edge("b", 1, 10, accessible=None, verified=True)]}
        self.assertIsNone(shortest_route(unknown_access, "a", "b", wheelchair=True))

    def test_osm_conversion_keeps_candidate_edges_unverified_and_does_not_connect_platforms(
        self,
    ):
        geo = {
            "timestamp": "2026-12-17T00:00:00Z",
            "features": [
                {
                    "type": "Feature",
                    "id": "way/1",
                    "properties": {"highway": "footway", "layer": "1"},
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[73.0, 19.0], [73.001, 19.0]],
                    },
                },
                {
                    "type": "Feature",
                    "id": "way/2",
                    "properties": {"highway": "steps"},
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[73.001, 19.0], [73.002, 19.0]],
                    },
                },
                {
                    "type": "Feature",
                    "id": "way/p",
                    "properties": {"railway": "platform", "ref": "1"},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [[73, 19], [73, 19.001], [73.001, 19.001], [73, 19]]
                        ],
                    },
                },
            ],
        }
        asset = build_candidate_graph(geo)
        self.assertEqual(asset["verification_status"], "UNVERIFIED")
        self.assertEqual(len(asset["platforms"]), 1)
        self.assertTrue(all(not e["verified"] for e in asset["edges"]))
        first, last = asset["nodes"][0]["node_id"], asset["nodes"][-1]["node_id"]
        self.assertIsNone(route_station_graph(asset, first, last))

    def test_unverified_edge_is_excluded_by_default(self):
        self.assertIsNone(
            shortest_route(
                {"a": [Edge("b", 1)]},
                "a",
                "b",
            )
        )

    def test_wheelchair_cannot_use_stairs_even_if_marked_accessible(self):
        graph = {
            "a": [
                Edge(
                    "b",
                    1,
                    mode="stairs",
                    accessible=True,
                    verified=True,
                )
            ]
        }

        self.assertIsNone(shortest_route(graph, "a", "b", wheelchair=True))

    def test_negative_uncertainty_rejected(self):
        with self.assertRaises(ValueError):
            rank_rescue_options(
                arrival=NOW,
                departure=NOW + timedelta(minutes=30),
                now=NOW,
                journey_version=1,
                assessment_id="a1",
                options=[RescueOption("walk", TimeRange(5, 10))],
                arrival_uncertainty_seconds=-60,
                departure_uncertainty_seconds=0,
            )

    def test_unidentified_alternative_is_not_recommended(self):
        result = rank_rescue_options(
            arrival=NOW,
            departure=NOW + timedelta(minutes=30),
            now=NOW,
            journey_version=1,
            assessment_id="a1",
            options=[
                RescueOption(
                    "alt",
                    TimeRange(5, 10),
                    RescueKind.ALTERNATIVE_SERVICE,
                )
            ],
            arrival_uncertainty_seconds=0,
            departure_uncertainty_seconds=0,
        )

        self.assertIsNone(result.recommended_option_id)


if __name__ == "__main__":
    unittest.main()
