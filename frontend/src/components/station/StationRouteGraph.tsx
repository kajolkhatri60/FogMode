import { Canvas } from '@react-three/fiber';
import {
  Html,
  Line,
  OrbitControls,
} from '@react-three/drei';
import type {
  NavigationResponse,
} from '../../api/types';

type Point = [number, number, number];

interface Props {
  route: NavigationResponse;
  activeNode?: string;
}

export function StationRouteGraph({
  route,
  activeNode,
}: Props) {
  function point(key: string): Point {
    const node = route.nodes[key];

    return [
      (node.x - 50) / 5,
      0.5,
      (node.y - 50) / 5,
    ];
  }

  const pathPoints = route.path
    .filter((key) => key in route.nodes)
    .map(point);

  const routeColor = route.stairs_excluded
    ? '#2563eb'
    : '#16805c';

  return (
    <div
      style={{
        height: 430,
        background: '#e9eeec',
        borderRadius: 14,
        overflow: 'hidden',
      }}
      aria-label="Interactive simulated station route graph"
    >
      <Canvas
        camera={{
          position: [17, 24, 23],
          fov: 47,
        }}
        dpr={[1, 1.5]}
      >
        <color
          attach="background"
          args={['#eef2ee']}
        />

        <ambientLight intensity={1.6} />

        <directionalLight
          position={[10, 20, 10]}
          intensity={2}
        />

        <gridHelper
          args={[26, 26, '#c1ceca', '#dbe2df']}
        />

        {route.edges
          .filter(
            (edge) =>
              edge.from in route.nodes &&
              edge.to in route.nodes,
          )
          .map((edge, index) => (
            <Line
              key={`${edge.from}-${edge.to}-${index}`}
              points={[
                point(edge.from),
                point(edge.to),
              ]}
              color="#a7b4ae"
              lineWidth={2}
            />
          ))}

        {pathPoints.length > 1 && (
          <Line
            points={pathPoints}
            color={routeColor}
            lineWidth={6}
          />
        )}

        {Object.entries(route.nodes).map(
          ([key, node]) => {
            const selected = key === activeNode;
            const onPath = route.path.includes(key);

            return (
              <group
                key={key}
                position={point(key)}
              >
                <mesh position={[0, 0.15, 0]}>
                  <cylinderGeometry
                    args={[0.65, 0.65, 0.3, 24]}
                  />

                  <meshStandardMaterial
                    color={
                      selected
                        ? '#d97706'
                        : onPath
                          ? routeColor
                          : '#94a3b8'
                    }
                  />
                </mesh>

                <mesh position={[0, 0.6, 0]}>
                  <sphereGeometry
                    args={[0.22, 16, 16]}
                  />

                  <meshStandardMaterial
                    color="#ffffff"
                  />
                </mesh>

                <Html
                  center
                  position={[0, 1.2, 0]}
                  style={{
                    pointerEvents: 'none',
                    whiteSpace: 'nowrap',
                    fontSize: 12,
                    fontWeight: 700,
                    color: '#203a30',
                    background: '#ffffff',
                    padding: '4px 7px',
                    borderRadius: 5,
                    border: selected
                      ? '2px solid #d97706'
                      : '1px solid #cbd5d1',
                  }}
                >
                  {node.label}
                </Html>
              </group>
            );
          },
        )}

        <OrbitControls
          makeDefault
          enableDamping
          minDistance={12}
          maxDistance={55}
          target={[0, 0, 0]}
        />
      </Canvas>
    </div>
  );
}
