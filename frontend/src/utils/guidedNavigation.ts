import type {
  NavigationResponse,
  NavigationSegment,
  ScenePoint,
} from '../api/types';

export interface RouteQuery {
  station: string;
  from_platform: string;
  to_platform: string;
  avoid_stairs: boolean;
  start_node?: string;
  journey_id?: string;
}

export function sampleSegment(
  segment: NavigationSegment,
  fraction: number,
): ScenePoint {
  const points = segment.scene_points;

  if (!points.length) return [0, 0, 0];
  if (points.length === 1) return points[0];

  const lengths = points.slice(1).map((point, index) =>
    Math.hypot(
      point[0] - points[index][0],
      point[1] - points[index][1],
      point[2] - points[index][2],
    ),
  );

  let remaining = lengths.reduce((a, b) => a + b, 0)
    * Math.max(0, Math.min(1, fraction));

  for (let i = 0; i < lengths.length; i++) {
    const length = lengths[i];

    if (remaining <= length && length > 0) {
      const a = points[i];
      const b = points[i + 1];
      const t = remaining / length;

      return [
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
      ];
    }

    remaining -= length;
  }

  return points[points.length - 1];
}

export function validRoute(
  route: NavigationResponse,
): boolean {
  return route.data_mode === 'REPLAY'
    && route.physically_verified === false
    && Array.isArray(route.segments)
    && Array.isArray(route.path)
    && route.segments.every(segment =>
      Array.isArray(segment.scene_points)
      && segment.scene_points.length >= 2
      && segment.scene_points.every(point =>
        point.length === 3 && point.every(Number.isFinite),
      ),
    )
    && route.path.every(node =>
      route.nodes[node]?.scene_position?.length === 3,
    );
}

const STORAGE_KEY = 'fogmode.navigation.geometry.v1';
const MAX_AGE = 24 * 60 * 60 * 1000;

interface SavedRoute {
  key: string;
  savedAt: number;
  route: NavigationResponse;
}

function routeKey(query: RouteQuery) {
  return JSON.stringify([
    query.station,
    query.from_platform,
    query.to_platform,
    query.avoid_stairs,
    query.start_node ?? '',
  ]);
}

function entries(): SavedRoute[] {
  try {
    const value = JSON.parse(
      localStorage.getItem(STORAGE_KEY) ?? '[]',
    ) as SavedRoute[];

    return Array.isArray(value)
      ? value.filter(entry =>
          Date.now() >= entry.savedAt
          && Date.now() - entry.savedAt < MAX_AGE
          && validRoute(entry.route),
        )
      : [];
  } catch {
    return [];
  }
}

export function saveRoute(
  query: RouteQuery,
  route: NavigationResponse,
) {
  if (route.status !== 'SIMULATED' || !validRoute(route)) return;

  try {
    // Store illustrative geometry only.
    // Never store owner tokens, journey IDs or private risk assessments.
    const geometry: NavigationResponse = {
      station_code: route.station_code,
      data_mode: 'REPLAY',
      source: route.source,
      status: route.status,
      physically_verified: false,
      stairs_excluded: route.stairs_excluded,
      duration_seconds: route.duration_seconds,
      distance_m: route.distance_m,
      nodes: route.nodes,
      edges: route.edges,
      path: route.path,
      instructions: route.instructions,
      segments: route.segments,
      disclaimer: route.disclaimer,
    };

    const key = routeKey(query);

    localStorage.setItem(STORAGE_KEY, JSON.stringify([
      { key, savedAt: Date.now(), route: geometry },
      ...entries().filter(entry => entry.key !== key),
    ].slice(0, 12)));
  } catch {
    // Navigation continues even if storage is unavailable.
  }
}

export function loadRoute(query: RouteQuery) {
  return entries().find(entry =>
    entry.key === routeKey(query),
  ) ?? null;
}
