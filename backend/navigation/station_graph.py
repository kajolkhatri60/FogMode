"""Convert an OSM GeoJSON extract into a candidate station graph without inventing links."""

from __future__ import annotations

import hashlib
import json
import math
from itertools import pairwise
from pathlib import Path

from backend.navigation.dijkstra import Edge, Route, shortest_route

WALKABLE_TAGS = {"footway", "steps", "path", "pedestrian", "corridor"}


def _distance_m(a: list[float], b: list[float]) -> float:
    lat1, lat2 = math.radians(a[1]), math.radians(b[1])
    dlat, dlon = lat2 - lat1, math.radians(b[0] - a[0])
    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )
    return 6_371_000 * 2 * math.asin(math.sqrt(h))


def _level(properties: dict) -> str | None:
    # Keep layer and level distinct when both exist; do not join features across unknown floors.
    if properties.get("level") is not None:
        return f"level:{properties['level']}"
    if properties.get("layer") is not None:
        return f"layer:{properties['layer']}"
    return None


def _node_id(coordinate: list[float], level: str | None) -> str:
    signature = f"{coordinate[0]:.7f},{coordinate[1]:.7f}|{level or 'unknown'}"
    return "kyn_" + hashlib.sha1(signature.encode()).hexdigest()[:12]


def build_candidate_graph(
    geojson: dict, station_code: str = "KYN", *, walk_speed_mps: float = 1.0
) -> dict:
    """Build OSM-derived candidate edges. Nothing is marked physically verified by this function."""
    if walk_speed_mps <= 0:
        raise ValueError("walk speed must be positive")
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    platforms: list[dict] = []
    component_parent: dict[str, str] = {}

    def find(x: str) -> str:
        component_parent.setdefault(x, x)
        if component_parent[x] != x:
            component_parent[x] = find(component_parent[x])
        return component_parent[x]

    def union(a: str, b: str) -> None:
        component_parent[find(a)] = find(b)

    pedestrian_features = 0
    for feature in geojson.get("features", []):
        props = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        if (
            props.get("railway") == "platform"
            or props.get("public_transport") == "platform"
        ):
            platforms.append(
                {
                    "osm_id": feature.get("id"),
                    "ref": props.get("ref"),
                    "geometry": geometry,
                }
            )
            continue
        if (
            props.get("highway") not in WALKABLE_TAGS
            or geometry.get("type") != "LineString"
        ):
            continue
        pedestrian_features += 1
        coords = geometry.get("coordinates") or []
        if len(coords) < 2:
            continue
        level = _level(props)
        ids = []
        for coordinate in coords:
            nid = _node_id(coordinate, level)
            ids.append(nid)
            nodes.setdefault(
                nid,
                {
                    "node_id": nid,
                    "latitude": coordinate[1],
                    "longitude": coordinate[0],
                    "level": level,
                    "landmark": None,
                    "platform": None,
                    "verified": False,
                    "source_osm_feature": feature.get("id"),
                },
            )
        wheelchair = props.get("wheelchair")
        accessible = (
            True
            if wheelchair == "yes"
            else False
            if wheelchair == "no" or props.get("highway") == "steps"
            else None
        )
        kind = "STAIRS" if props.get("highway") == "steps" else "WALK"
        is_oneway = props.get("oneway") in ("yes", "1", "true")
        for segment, (a, b) in enumerate(pairwise(coords)):
            dist = _distance_m(a, b)
            weight_seconds = dist / walk_speed_mps
            base = {
                "distance_m": round(dist, 2),
                "kind": kind,
                "verified": False,
                "accessible": accessible,
                "condition": "UNKNOWN",
                "osm_feature_id": feature.get("id"),
                "segment": segment,
                "weight_seconds_estimate": round(weight_seconds, 2),
                "weight_basis": "PROVISIONAL_WALK_SPEED",
                "geometry": {"type": "LineString", "coordinates": [a, b]},
            }
            edges.append(
                {
                    "edge_id": f"{feature.get('id')}:{segment}:fwd",
                    "from_node_id": ids[segment],
                    "to_node_id": ids[segment + 1],
                    **base,
                }
            )
            union(ids[segment], ids[segment + 1])
            if not is_oneway:
                edges.append(
                    {
                        "edge_id": f"{feature.get('id')}:{segment}:rev",
                        "from_node_id": ids[segment + 1],
                        "to_node_id": ids[segment],
                        **base,
                        "geometry": {"type": "LineString", "coordinates": [b, a]},
                    }
                )
    # OSM station node is metadata only; no artificial connection is made to paths/platforms.
    station_features = [
        f
        for f in geojson.get("features", [])
        if (f.get("properties") or {}).get("ref") == station_code
    ]
    component_count = len({find(nid) for nid in nodes}) if nodes else 0
    return {
        "station_code": station_code,
        "graph_version": "osm-candidate-v1",
        "verification_status": "UNVERIFIED",
        "source": "OPENSTREETMAP_OVERPASS_GEOJSON",
        "source_timestamp": geojson.get("timestamp"),
        "attribution": "© OpenStreetMap contributors; ODbL",
        "walk_speed_mps_assumption": walk_speed_mps,
        "pedestrian_feature_count": pedestrian_features,
        "candidate_component_count": component_count,
        "platforms": platforms,
        "nodes": list(nodes.values()),
        "edges": edges,
        "station_feature_count": len(station_features),
        "limitations": [
            "No physical verification was supplied.",
            "No platform-to-path connectors are inferred.",
            "Level/layer gaps remain unknown; geometries are not joined by proximity.",
            "No walking time is operationally verified; Dijkstra excludes all candidate edges by default.",
        ],
    }


def load_dijkstra_graph(asset: dict) -> dict[str, list[Edge]]:
    """Load only edge weights/verification flags from a station graph asset."""
    graph: dict[str, list[Edge]] = {}
    for raw in asset.get("edges", []):
        seconds = raw.get("weight_seconds_estimate")
        distance = raw.get("distance_m")
        if seconds is None or distance is None:
            continue
        graph.setdefault(raw["from_node_id"], []).append(
            Edge(
                target=raw["to_node_id"],
                minutes=float(seconds) / 60 if seconds is not None else 0,
                distance_m=float(distance),
                mode=raw.get("kind", "WALK").lower(),
                accessible=raw.get("accessible"),
                verified=raw.get("verified") is True,
            )
        )
    return graph


def route_station_graph(
    asset: dict,
    start_node_id: str,
    destination_node_id: str,
    *,
    wheelchair: bool = False,
) -> Route | None:
    """Route on a candidate asset only through individually verified edges."""
    return shortest_route(
        load_dijkstra_graph(asset),
        start_node_id,
        destination_node_id,
        wheelchair=wheelchair,
    )


def convert_geojson_file(
    source: str | Path, destination: str | Path, station_code: str = "KYN"
) -> dict:
    geo = json.loads(Path(source).read_text(encoding="utf-8"))
    graph = build_candidate_graph(geo, station_code)
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    Path(destination).write_text(json.dumps(graph, indent=2), encoding="utf-8")
    return graph
