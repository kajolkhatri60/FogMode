import type {
  NavigationResponse,
  ScenePoint,
} from '../../api/types';

export function GuidedStationMap({
  route,
  position,
}: {
  route: NavigationResponse;
  position: ScenePoint | null;
}) {
  const nodes = Object.entries(route.nodes);

  const points = [
    ...nodes.map(([, node]) => node.scene_position),
    ...route.segments.flatMap(segment => segment.scene_points),
  ];

  if (!points.length) {
    return <p>No station route available.</p>;
  }

  const minX = Math.min(...points.map(point => point[0])) - 8;
  const maxX = Math.max(...points.map(point => point[0])) + 8;
  const minZ = Math.min(...points.map(point => point[2])) - 8;
  const maxZ = Math.max(...points.map(point => point[2])) + 8;

  const project = (point: ScenePoint) => [
    44 + (point[0] - minX) / (maxX - minX) * 272,
    32 + (point[2] - minZ) / (maxZ - minZ) * 246,
  ];

  const polyline = (values: ScenePoint[]) =>
    values.map(point => project(point).join(',')).join(' ');

  const marker = position ? project(position) : null;

  return (
    <svg
      viewBox="0 0 360 310"
      className="gn-map"
      role="img"
      aria-label="Illustrative Kalyan station transfer route"
    >
      <rect width="360" height="310" fill="#e6ebe3" />

      {nodes.filter(([id]) => /^P[247]$/.test(id)).map(([id, node]) => {
        const [, y] = project(node.scene_position);

        return (
          <g key={id}>
            <rect
              x="10" y={y - 15} width="340" height="30" rx="5"
              fill="#fafbf7" stroke="#c5cec4"
            />
            <text x="20" y={y + 4} fontSize="12" fill="#52645a">
              Platform {id.slice(1)}
            </text>
          </g>
        );
      })}

      {route.edges.map((edge, index) => {
        const a = route.nodes[edge.from]?.scene_position;
        const b = route.nodes[edge.to]?.scene_position;

        if (!a || !b) return null;

        return (
          <polyline
            key={index}
            points={polyline([a, b])}
            fill="none"
            stroke="#b3c4b8"
            strokeWidth="2"
            strokeDasharray="4 5"
          />
        );
      })}

      {route.segments.map((segment, index) => (
        <g key={index}>
          <polyline
            points={polyline(segment.scene_points)}
            fill="none"
            stroke="white"
            strokeWidth="9"
            strokeLinejoin="round"
            strokeLinecap="round"
          />
          <polyline
            points={polyline(segment.scene_points)}
            fill="none"
            stroke="#2477ed"
            strokeWidth="5"
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        </g>
      ))}

      {route.path.map((id, index) => {
        const node = route.nodes[id];
        if (!node) return null;

        const [x, y] = project(node.scene_position);

        return (
          <g key={`${id}-${index}`}>
            <circle
              cx={x}
              cy={y}
              r="7"
              fill={index === route.path.length - 1 ? '#155748' : '#fff'}
              stroke="#155748"
              strokeWidth="2"
            />
            <text
              x={x}
              y={y + 3}
              fontSize="8"
              fontWeight="bold"
              textAnchor="middle"
              fill={index === route.path.length - 1 ? '#fff' : '#155748'}
            >
              {index + 1}
            </text>
          </g>
        );
      })}

      {marker && (
        <g>
          <circle cx={marker[0]} cy={marker[1]} r="17" fill="#2477ed" opacity=".18"/>
          <circle
            cx={marker[0]}
            cy={marker[1]}
            r="8"
            fill="#2477ed"
            stroke="white"
            strokeWidth="3"
          />
        </g>
      )}
    </svg>
  );
}
