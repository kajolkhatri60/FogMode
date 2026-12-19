"""Accessibility-aware navigation for an explicitly synthetic station."""

from backend.navigation.dijkstra import Edge, shortest_route
from backend.services.replay_resolver import JourneyDataUnavailableError

DEMO_NODES = {
    "P2": {"label": "Platform 2", "x": 10, "y": 20},
    "P4": {"label": "Platform 4", "x": 50, "y": 50},
    "P7": {"label": "Platform 7", "x": 90, "y": 80},
    "BRIDGE": {"label": "Footbridge", "x": 50, "y": 20},
    "LIFT_A": {"label": "Lift A", "x": 10, "y": 50},
    "LIFT_B": {"label": "Lift B", "x": 90, "y": 50},
}

DEMO_LINKS = [
    ("P2", "BRIDGE", 2, 60, "stairs", False),
    ("BRIDGE", "P4", 2, 50, "stairs", False),
    ("BRIDGE", "P7", 3, 90, "stairs", False),
    ("P2", "LIFT_A", 2, 40, "lift", True),
    ("LIFT_A", "P4", 3, 100, "walk", True),
    ("P4", "LIFT_B", 3, 100, "walk", True),
    ("LIFT_B", "P7", 2, 40, "lift", True),
]


def navigation_route(query: dict) -> dict:
    if query.get("data_mode") != "REPLAY":
        raise JourneyDataUnavailableError(
            "No physically verified station route is available."
        )

    if query.get("station") != "KYN":
        raise ValueError("Demonstration station must be KYN.")

    start = "P" + query.get("from_platform", "")
    destination = "P" + query.get("to_platform", "")

    if start not in {"P2", "P4", "P7"} or destination not in {"P2", "P4", "P7"}:
        raise ValueError("Unsupported demonstration platform.")

    avoid_stairs = query.get("avoid_stairs", "false")

    if avoid_stairs not in ("true", "false"):
        raise ValueError("Invalid accessibility preference.")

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
        start,
        destination,
        wheelchair=avoid_stairs == "true",
    )

    return {
        "station_code": "KYN",
        "data_mode": "REPLAY",
        "source": "SYNTHETIC_STATION_GRAPH",
        "status": "SIMULATED" if route else "NO_ROUTE",
        "physically_verified": False,
        "stairs_excluded": avoid_stairs == "true",
        "duration_seconds": round(route.minutes * 60) if route else None,
        "distance_m": route.distance_m if route else None,
        "nodes": DEMO_NODES,
        "edges": [{"from": link[0], "to": link[1]} for link in DEMO_LINKS],
        "path": route.nodes if route else [],
        "instructions": [
            f"Proceed to {DEMO_NODES[node]['label']}." for node in route.nodes[1:]
        ]
        if route
        else [],
        "disclaimer": (
            "Illustrative station layout only. "
            "Do not use for physical station navigation."
        ),
    }
