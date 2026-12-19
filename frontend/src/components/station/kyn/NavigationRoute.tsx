import { useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import { Line } from '@react-three/drei';
import * as THREE from 'three';

/**
 * Subtle glowing blue/emerald navigation path running strictly along
 * walkable platform decks, staircases/lifts, and footbridge decks.
 */
export function NavigationRoute({
  points,
  playing,
  color = '#2458f0',
}: {
  points: THREE.Vector3[];
  playing: boolean;
  color?: string;
}) {
  const arrowRefs = useRef<(THREE.Mesh | null)[]>([]);
  const pulseRef = useRef<THREE.Mesh>(null);
  const curve = useMemo(() => new THREE.CatmullRomCurve3(points, false, 'catmullrom', 0.04), [points]);
  const up = useMemo(() => new THREE.Vector3(0, 1, 0), []);
  const tangent = useMemo(() => new THREE.Vector3(), []);

  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    if (pulseRef.current) {
      const s = 1 + Math.sin(t * 3.4) * 0.25;
      pulseRef.current.scale.set(s, s, 1);
    }
    arrowRefs.current.forEach((m, i) => {
      if (!m) return;
      const u = playing ? ((t * 0.14 + i / 6) % 1) : ((i + 0.5) / 6);
      m.position.copy(curve.getPointAt(u));
      curve.getTangentAt(u, tangent).normalize();
      m.quaternion.setFromUnitVectors(up, tangent);
    });
  });

  const start = points[0];
  const end = points[points.length - 1];

  return (
    <group>
      {/* Subtle wide glow halo ribbon */}
      <Line points={points} color="#4d88ff" lineWidth={8.5} transparent opacity={0.34} />
      {/* Crisp core navigation path */}
      <Line points={points} color={color} lineWidth={4} />

      {/* Animated directional arrow chevrons */}
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <mesh key={i} ref={(el) => { arrowRefs.current[i] = el; }}>
          <coneGeometry args={[1.15, 2.5, 4]} />
          <meshStandardMaterial color="#ffffff" emissive={color} emissiveIntensity={1.2} />
        </mesh>
      ))}

      {/* Start pulsing location halo */}
      <mesh ref={pulseRef} position={[start.x, start.y - 0.1, start.z]} rotation={[-Math.PI / 2, 0, 0]}>
        <ringGeometry args={[2.0, 3.6, 32]} />
        <meshBasicMaterial color={color} transparent opacity={0.55} side={THREE.DoubleSide} />
      </mesh>
      <mesh position={[start.x, start.y - 0.05, start.z]} rotation={[-Math.PI / 2, 0, 0]}>
        <circleGeometry args={[1.5, 24]} />
        <meshBasicMaterial color={color} side={THREE.DoubleSide} />
      </mesh>

      {/* Destination emerald ring */}
      <mesh position={[end.x, end.y - 0.05, end.z]} rotation={[-Math.PI / 2, 0, 0]}>
        <circleGeometry args={[1.5, 24]} />
        <meshBasicMaterial color="#10b981" side={THREE.DoubleSide} />
      </mesh>
    </group>
  );
}