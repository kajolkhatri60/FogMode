import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { BROAD_GAUGE_M } from './constants';
import type { StationPbrSet } from './textures';

/**
 * Broad-gauge (1.676m) Indian Railways ballasted double-track corridor with:
 * - Real Poly Haven bicolour_gravel PBR ballast bed (diffuse + normal + roughness)
 * - Instanced concrete PSC sleepers
 * - Continuous metallic steel running rails
 * - Authentic OHE (Overhead Equipment) steel portal gantries & catenary wires
 */
export function RailwayTrack({
  zCenter,
  lengthM = 660,
  textures,
}: {
  zCenter: number;
  lengthM?: number;
  textures: StationPbrSet;
}) {
  const sleepersRef = useRef<THREE.InstancedMesh>(null);
  const sleeperSpacing = 2.4;
  const perTrack = Math.floor(lengthM / sleeperSpacing);
  const totalSleepers = perTrack * 2;
  const trackOffsets = [-2.6, 2.6];

  useEffect(() => {
    if (!sleepersRef.current) return;
    const dummy = new THREE.Object3D();
    let idx = 0;
    for (const off of trackOffsets) {
      for (let i = 0; i < perTrack; i++) {
        const x = -lengthM / 2 + i * sleeperSpacing + 1;
        dummy.position.set(x, 0.14, zCenter + off);
        dummy.updateMatrix();
        sleepersRef.current.setMatrixAt(idx++, dummy.matrix);
      }
    }
    sleepersRef.current.instanceMatrix.needsUpdate = true;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [zCenter, lengthM]);

  const gantryXs = [-260, -195, -130, -65, 0, 65, 130, 195, 260];

  return (
    <group>
      {/* Textured crushed-granite railway ballast formation */}
      <mesh position={[0, 0.04, zCenter]} receiveShadow>
        <boxGeometry args={[lengthM, 0.18, 12.6]} />
        <meshStandardMaterial
          map={textures.ballastDiff}
          normalMap={textures.ballastNor}
          normalScale={new THREE.Vector2(1.1, 1.1)}
          roughnessMap={textures.ballastRough}
          color="#7c756c"
          roughness={0.98}
        />
      </mesh>

      {/* Instanced concrete PSC sleepers */}
      <instancedMesh ref={sleepersRef} args={[undefined, undefined, totalSleepers]} receiveShadow>
        <boxGeometry args={[0.32, 0.16, 2.75]} />
        <meshStandardMaterial color="#8c867e" roughness={0.92} />
      </instancedMesh>

      {/* Broad-gauge (1.676m) steel running rails */}
      {trackOffsets.map((off) =>
        [-BROAD_GAUGE_M / 2, BROAD_GAUGE_M / 2].map((rOff) => (
          <mesh key={`${off}-${rOff}`} position={[0, 0.3, zCenter + off + rOff]}>
            <boxGeometry args={[lengthM, 0.18, 0.14]} />
            <meshStandardMaterial color="#67707a" metalness={0.85} roughness={0.28} />
          </mesh>
        )),
      )}

      {/* Indian Railways 25kV AC Overhead Equipment (OHE) portal gantries & wires */}
      {gantryXs.map((gx) => (
        <group key={gx} position={[gx, 0, zCenter]}>
          {/* Twin galvanized H-beam lattice masts */}
          {[-5.6, 5.6].map((mz) => (
            <mesh key={mz} position={[0, 3.8, mz]} castShadow>
              <boxGeometry args={[0.32, 7.6, 0.32]} />
              <meshStandardMaterial color="#6e7780" metalness={0.72} roughness={0.38} />
            </mesh>
          ))}
          {/* Overhead portal boom beam */}
          <mesh position={[0, 6.85, 0]} castShadow>
            <boxGeometry args={[0.36, 0.42, 11.8]} />
            <meshStandardMaterial color="#6e7780" metalness={0.72} roughness={0.38} />
          </mesh>
          {/* Ceramic insulator drop brackets over each track */}
          {trackOffsets.map((off) => (
            <mesh key={off} position={[0, 6.2, off]}>
              <cylinderGeometry args={[0.12, 0.12, 1.0, 6]} />
              <meshStandardMaterial color="#4e463e" roughness={0.5} />
            </mesh>
          ))}
        </group>
      ))}

      {/* Fine copper-oxidized contact & catenary messenger wires */}
      {trackOffsets.map((off) => (
        <group key={`wire-${off}`}>
          <mesh position={[0, 5.65, zCenter + off]}>
            <boxGeometry args={[lengthM, 0.04, 0.04]} />
            <meshStandardMaterial color="#2f353b" metalness={0.8} roughness={0.4} />
          </mesh>
          <mesh position={[0, 6.45, zCenter + off]}>
            <boxGeometry args={[lengthM, 0.035, 0.035]} />
            <meshStandardMaterial color="#3c434a" metalness={0.8} roughness={0.4} />
          </mesh>
        </group>
      ))}
    </group>
  );
}