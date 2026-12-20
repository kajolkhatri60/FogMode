"""Journey-aware navigation using an explicitly synthetic station graph."""

from itertools import pairwise

from backend.models.dashboard import JourneyResponse
from backend.models.journey import DataMode
from backend.navigation.dijkstra import Edge, shortest_route
from backend.services.decision_bridge import build_risk_assessment
from backend.services.railway_refresh import EvidenceMode, RailwayEvidence
from backend.services.replay_resolver import JourneyDataUnavailableError

# Illustrative coordinates aligned with the existing KYN Three.js model.
# These are not physically surveyed station coordinates.
BRIDGE_X = 37.5
FLOOR_Y = 1.6
BRIDGE_Y = 7.9
STAIR_TOP_X = 40.65
STAIR_BOTTOM_X = 51.15
LIFT_X = 33.05

PLATFORM_Z = {
    "P2": -2.0,
    "P4": 22.8,
    "P7": 47.6,
}

DEMO_NODES = {
    "P2": {
        "label": "Platform 2",
        "x": 18,
        "y": 20,
        "scene_position": [70, FLOOR_Y, -2],
    },
    "P4": {
        "label": "Platform 4",
        "x": 18,
        "y": 50,
        "scene_position": [70, FLOOR_Y, 22.8],
    },
    "P7": {
        "label": "Platform 7",
        "x": 18,
        "y": 80,
        "scene_position": [70, FLOOR_Y, 47.6],
    },
    "BRIDGE": {
        "label": "Footbridge",
        "x": 52,
        "y": 50,
        "scene_position": [BRIDGE_X, BRIDGE_Y, 22.8],
    },
    "LIFT_A": {
        "label": "Lift near Platform 2",
        "x": 85,
        "y": 20,
        "scene_position": [BRIDGE_X, BRIDGE_Y, -2],
    },
    "LIFT_B": {
        "label": "Lift near Platform 7",
        "x": 85,
        "y": 80,
        "scene_position": [BRIDGE_X, BRIDGE_Y, 47.6],
    },
}

# Time and distance values are illustrative replay estimates.
DEMO_LINKS = [
    ("P2", "BRIDGE", 2, 60, "stairs", False),
    ("P4", "BRIDGE", 2, 50, "stairs", False),
    ("BRIDGE", "P7", 3, 90, "stairs", False),
    ("P2", "LIFT_A", 2, 40, "lift", True),
    ("LIFT_A", "P4", 3, 100, "lift", True),
    ("P4", "LIFT_B", 3, 100, "lift", True),
    ("LIFT_A", "LIFT_B", 6, 200, "walk", True),
    ("LIFT_B", "P7", 2, 40, "lift", True),
]


def stair_up(platform):
    z = PLATFORM_Z[platform]

    return [
        [70, FLOOR_Y, z],
        [STAIR_BOTTOM_X, FLOOR_Y, z],
        [STAIR_TOP_X, BRIDGE_Y, z],
        [BRIDGE_X, BRIDGE_Y, z],
        [BRIDGE_X, BRIDGE_Y, 22.8],
    ]


def lift_up(platform, bridge_z):
    z = PLATFORM_Z[platform]

    return [
        [70, FLOOR_Y, z],
        [70, FLOOR_Y, z + 2.5],
        [LIFT_X, FLOOR_Y, z + 2.5],
        [LIFT_X, FLOOR_Y, z],
        [LIFT_X, BRIDGE_Y, z],
        [BRIDGE_X, BRIDGE_Y, z],
        [BRIDGE_X, BRIDGE_Y, bridge_z],
    ]


def segment_geometry(a, b):
    if a in PLATFORM_Z and b == "BRIDGE":
        return stair_up(a)

    if a == "BRIDGE" and b in PLATFORM_Z:
        return list(reversed(stair_up(b)))

    if a in PLATFORM_Z and b in {"LIFT_A", "LIFT_B"}:
        bridge_z = DEMO_NODES[b]["scene_position"][2]
        return lift_up(a, bridge_z)

    if a in {"LIFT_A", "LIFT_B"} and b in PLATFORM_Z:
        bridge_z = DEMO_NODES[a]["scene_position"][2]
        return list(reversed(lift_up(b, bridge_z)))

    return [
        DEMO_NODES[a]["scene_position"],
        DEMO_NODES[b]["scene_position"],
    ]


def route_instruction(a, b, mode):
    destination = DEMO_NODES[b]["label"]

    if mode == "stairs":
        if b == "BRIDGE":
            return "Walk to the staircase and ascend to the footbridge."

        return f"Cross the footbridge and descend to {destination}."

    if mode == "lift":
        if b in {"LIFT_A", "LIFT_B"}:
            return (
                "Proceed to the lift, ascend to footbridge level, "
                "and follow the highlighted accessible route."
            )

        return f"Follow the footbridge and use the lift to reach {destination}."

    return f"Continue along the highlighted walkway to {destination}."


def navigation_route(query: dict, journey: JourneyResponse | None = None) -> dict:
    if query.get("data_mode") != "REPLAY":
        raise JourneyDataUnavailableError(
            "No physically verified station route is available."
        )

    if journey is not None and journey.data_mode != DataMode.REPLAY:
        raise JourneyDataUnavailableError(
            "Verified navigation is unavailable for this real journey."
        )

    station = query.get("station")

    if journey is not None:
        station = journey.connection_station

    if station != "KYN":
        raise ValueError("Demonstration station must be KYN.")

    from_platform = query.get("from_platform")
    to_platform = query.get("to_platform")

    if journey is not None:
        inbound = journey.legs[0].interchange_snapshot
        outbound = journey.legs[1].interchange_snapshot

        if not from_platform and inbound is not None:
            from_platform = inbound.platform

        if not to_platform and outbound is not None:
            to_platform = outbound.platform

    start = "P" + (from_platform or "")
    destination = "P" + (to_platform or "")

    if start not in PLATFORM_Z or destination not in PLATFORM_Z:
        raise ValueError("Unsupported or unknown demonstration platform.")

    avoid_stairs = query.get("avoid_stairs", "false")

    if avoid_stairs not in ("true", "false"):
        raise ValueError("Invalid accessibility preference.")

    exclude_stairs = avoid_stairs == "true"

    if journey is not None:
        exclude_stairs = exclude_stairs or journey.passenger_profile.stairs_excluded

    # Rerouting may begin at a confirmed replay checkpoint.
    checkpoint = query.get("start_node") or start

    if checkpoint not in DEMO_NODES:
        raise ValueError("Unknown replay checkpoint.")

    graph: dict[str, list[Edge]] = {}

    for a, b, minutes, distance, mode, accessible in DEMO_LINKS:
        graph.setdefault(a, []).append(
            Edge(b, minutes, distance, mode, accessible, True)
        )

        graph.setdefault(b, []).append(
            Edge(a, minutes, distance, mode, accessible, True)
        )

    route = shortest_route(
        graph,
        checkpoint,
        destination,
        wheelchair=exclude_stairs,
    )

    segments = []

    if route is not None:
        for a, b in pairwise(route.nodes):
            link = next(
                item for item in DEMO_LINKS if (item[0], item[1]) in ((a, b), (b, a))
            )

            segments.append(
                {
                    "from": a,
                    "to": b,
                    "mode": link[4],
                    "accessible": link[5],
                    "duration_seconds": round(link[2] * 60),
                    "distance_m": link[3],
                    "instruction": route_instruction(a, b, link[4]),
                    "scene_points": segment_geometry(a, b),
                }
            )

    assessment = None
    scenario_preview = False

    if journey is not None:
        inbound = journey.legs[0].interchange_snapshot
        outbound = journey.legs[1].interchange_snapshot

        scenario_preview = (
            inbound is None
            or outbound is None
            or from_platform != inbound.platform
            or to_platform != outbound.platform
            or checkpoint != start
        )

        # Connection assessment uses the entire platform transfer.
        # A partial checkpoint route must not be mistaken for the
        # passenger's complete transfer requirement.
        full_route = shortest_route(
            graph,
            start,
            destination,
            wheelchair=exclude_stairs,
        )

        profile = journey.passenger_profile.model_copy(
            update={"avoid_stairs": exclude_stairs}
        )

        assessment = build_risk_assessment(
            now=journey.assessment.evaluated_at,
            data_mode=DataMode.REPLAY,
            passenger_profile=profile,
            evidences=(
                RailwayEvidence(
                    inbound,
                    EvidenceMode.LIVE,
                    "NAVIGATION_REPLAY",
                ),
                RailwayEvidence(
                    outbound,
                    EvidenceMode.LIVE,
                    "NAVIGATION_REPLAY",
                ),
            ),
            route_minutes=full_route.minutes if full_route else None,
            route_accessible=True if full_route and exclude_stairs else None,
            arrival_uncertainty_seconds=60,
            departure_uncertainty_seconds=60,
        )

    return {
        "station_code": "KYN",
        "data_mode": "REPLAY",
        "source": "SYNTHETIC_STATION_GRAPH",
        "status": "SIMULATED" if route else "NO_ROUTE",
        "physically_verified": False,
        "stairs_excluded": exclude_stairs,
        "from_platform": from_platform,
        "to_platform": to_platform,
        "journey_id": journey.journey_id if journey else None,
        "journey_version": journey.version if journey else None,
        "scenario_preview": scenario_preview,
        "duration_seconds": round(route.minutes * 60) if route else None,
        "distance_m": route.distance_m if route else None,
        "personalized_transfer_seconds": (
            assessment.transfer.estimate_seconds if assessment is not None else None
        ),
        "connection_assessment": (
            assessment.model_dump(mode="json") if assessment is not None else None
        ),
        "nodes": DEMO_NODES,
        "edges": [{"from": link[0], "to": link[1]} for link in DEMO_LINKS],
        "path": route.nodes if route else [],
        "segments": segments,
        "instructions": [segment["instruction"] for segment in segments],
        "disclaimer": (
            "Illustrative station layout and transfer estimates. "
            "Not verified physical station navigation."
        ),
    }
