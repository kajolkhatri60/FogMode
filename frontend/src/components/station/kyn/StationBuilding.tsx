import { Suspense } from 'react';
import * as THREE from 'three';
import { RoadBarrier } from './PolyHavenProps';
import type { StationPbrSet } from './textures';

export function StationBuilding({ textures }: { textures: StationPbrSet }) {
  const parkedColors = ['#e8eaee', '#2c3d52', '#8c96a0', '#b44038', '#d4a62e', '#f0f0ec', '#42524c'];
  return (
    <group position={[-48, 0, -56]}>
      {/* Paved forecourt & parking lot (Ref #1 upper-left) */}
      <mesh position={[-28, 0.12, -16]} receiveShadow>
        <boxGeometry args={[210, 0.24, 46]} />
        <meshStandardMaterial
          map={textures.paveDiff}
          normalMap={textures.paveNor}
          normalScale={new THREE.Vector2(0.5, 0.5)}
          roughnessMap={textures.paveRough}
          color="#b8b2a6"
          roughness={0.88}
        />
      </mesh>

      {/* Main 3-storey cream/sandstone central station building (Ref #1) */}
      <mesh position={[12, 7.6, 0]} castShadow receiveShadow>
        <boxGeometry args={[92, 15.2, 22]} />
        <meshStandardMaterial
          map={textures.plasterDiff}
          normalMap={textures.plasterNor}
          normalScale={new THREE.Vector2(0.6, 0.6)}
          roughnessMap={textures.plasterRough}
          color="#e2d9c6"
          roughness={0.88}
        />
      </mesh>

      {/* Lower secondary ticket/concourse wing on left matching Ref #1 */}
      <mesh position={[-62, 4.6, 1]} castShadow receiveShadow>
        <boxGeometry args={[62, 9.2, 19]} />
        <meshStandardMaterial
          map={textures.plasterDiff}
          normalMap={textures.plasterNor}
          color="#dcd3c1"
          roughness={0.9}
        />
      </mesh>

      {/* Long bright sky-blue corrugated overhang awnings facing platform & forecourt (Ref #1!) */}
      {[-62, 12].map((ax, idx) => (
        <mesh
          key={ax}
          position={[ax, idx === 0 ? 5.2 : 6.4, 13.8]}
          rotation={[0.16, 0, 0]}
          castShadow
        >
          <boxGeometry args={[idx === 0 ? 64 : 88, 0.24, 7.8]} />
          <meshStandardMaterial map={textures.skyBlueRoof} color="#a4d2fa" metalness={0.42} roughness={0.42} />
        </mesh>
      ))}
      <mesh position={[-62, 5.2, -11.4]} rotation={[-0.16, 0, 0]} castShadow>
        <boxGeometry args={[52, 0.24, 6.8]} />
        <meshStandardMaterial map={textures.skyBlueRoof} color="#a4d2fa" metalness={0.42} roughness={0.42} />
      </mesh>

      {/* Recessed windows & arched colonnade along main block */}
      {Array.from({ length: 10 }, (_, i) => {
        const wx = -26 + i * 8.4;
        return (
          <group key={i} position={[wx, 0, 11.1]}>
            <mesh position={[0, 3.3, -0.2]}>
              <boxGeometry args={[5.2, 4.8, 0.25]} />
              <meshStandardMaterial color="#1f2a36" roughness={0.18} metalness={0.62} />
            </mesh>
            <mesh position={[0, 10.6, -0.05]}>
              <boxGeometry args={[4.4, 2.7, 0.25]} />
              <meshStandardMaterial color="#273442" roughness={0.18} metalness={0.64} />
            </mesh>
            <mesh position={[0, 10.6, -22.25]}>
              <boxGeometry args={[4.4, 2.7, 0.25]} />
              <meshStandardMaterial color="#273442" roughness={0.18} metalness={0.64} />
            </mesh>
          </group>
        );
      })}

      {/* Rooftop cornice, raised parapet & AC condenser units */}
      <mesh position={[12, 15.6, 0]} castShadow>
        <boxGeometry args={[94, 1.0, 23.2]} />
        <meshStandardMaterial color="#b4aa98" roughness={0.92} />
      </mesh>
      {[-16, -2, 22, 36].map((ux) => (
        <mesh key={ux} position={[ux, 16.8, -3]} castShadow>
          <boxGeometry args={[4.6, 1.7, 3.2]} />
          <meshStandardMaterial color="#7e858c" metalness={0.45} roughness={0.55} />
        </mesh>
      ))}

      {/* Iconic Central Railway KALYAN JN rooftop fascia signboard */}
      <mesh position={[12, 18.4, 11.1]} castShadow>
        <boxGeometry args={[28, 4.4, 0.65]} />
        <meshStandardMaterial map={textures.signboard} roughness={0.55} />
      </mesh>
      <mesh position={[12, 18.4, -11.1]} castShadow>
        <boxGeometry args={[28, 4.4, 0.65]} />
        <meshStandardMaterial map={textures.signboard} roughness={0.55} />
      </mesh>

      {/* Parked cars & autos in station forecourt parking lot (Ref #1) */}
      {Array.from({ length: 14 }, (_, i) => {
        const px = -112 + (i % 7) * 9.5;
        const pz = i < 7 ? -24 : -32;
        return (
          <group key={i} position={[px, 0.55, pz]}>
            <mesh castShadow position={[0, 0.35, 0]}><boxGeometry args={[4.2, 0.85, 1.85]} /><meshStandardMaterial color={parkedColors[i % parkedColors.length]} roughness={0.32} metalness={0.45} /></mesh>
            <mesh castShadow position={[-0.2, 0.98, 0]}><boxGeometry args={[2.2, 0.6, 1.6]} /><meshStandardMaterial color="#273442" roughness={0.16} metalness={0.6} /></mesh>
          </group>
        );
      })}

      {/* REAL CC0 Poly Haven GLTF concrete road barriers guarding the station entrance */}
      <Suspense fallback={null}>
        {[-95, -75, -55, -35, -15].map((bx) => (
          <RoadBarrier key={bx} position={[bx, 0.25, -16.5]} />
        ))}
      </Suspense>
    </group>
  );
}