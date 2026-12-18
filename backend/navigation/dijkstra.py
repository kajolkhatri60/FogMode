from __future__ import annotations

import heapq
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Edge:
    target: str
    minutes: float
    distance_m: float = 0
    mode: str = "walk"
    accessible: bool | None = None
    verified: bool = False

    def __post_init__(self) -> None:
        if not self.target or not math.isfinite(self.minutes) or self.minutes < 0:
            raise ValueError(
                "routing edges need a target and a finite nonnegative time"
            )
        if not math.isfinite(self.distance_m) or self.distance_m < 0:
            raise ValueError("routing edge distance must be finite and nonnegative")


@dataclass(frozen=True)
class Route:
    nodes: list[str]
    minutes: float
    distance_m: float


def shortest_route(
    graph: dict[str, list[Edge]],
    start: str,
    destination: str,
    *,
    wheelchair: bool = False,
    closed_edges: set[tuple[str, str]] | None = None,
) -> Route | None:
    """Return fastest path over verified, permitted, nonnegative directed edges."""
    if start not in graph:
        return None
    closed_edges = closed_edges or set()
    queue = [(0.0, start)]
    cost = {start: 0.0}
    parent: dict[str, tuple[str, float]] = {}
    while queue:
        minutes, node = heapq.heappop(queue)
        if minutes != cost.get(node):
            continue
        if node == destination:
            path, distance = [node], 0.0
            while path[-1] != start:
                prev, meters = parent[path[-1]]
                distance += meters
                path.append(prev)
            return Route(list(reversed(path)), minutes, distance)
        for edge in graph.get(node, []):
            if (
                edge.verified is not True
                or (
                    wheelchair
                    and (
                        edge.accessible is not True
                        or edge.mode.lower() in {"stairs", "steps"}
                    )
                )
                or (node, edge.target) in closed_edges
            ):
                continue
            candidate = minutes + edge.minutes
            if candidate < cost.get(edge.target, float("inf")):
                cost[edge.target] = candidate
                parent[edge.target] = (node, edge.distance_m)
                heapq.heappush(queue, (candidate, edge.target))
    return None
