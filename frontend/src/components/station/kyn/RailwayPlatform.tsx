import { Suspense, useEffect, useRef } from 'react';
import * as THREE from 'three';
import { PLATFORM_HEIGHT_M, stationX } from './constants';
import { PlatformRoof } from './PlatformRoof';
import { ModularSeating, PlatformBench, PlatformTrashCan } from './PolyHavenProps';
import type { StationPbrSet } from './textures';

function PlatformCrowd({ lengthM, widthM, deckY, count }: { lengthM: number; widthM: number; deckY: number; count: number }) {
  const bodyRef = useRef<THREE.InstancedMesh>(null);
  const headRef = useRef<THREE.InstancedMesh>(null);

  useEffect(() => {
    if (!bodyRef.current || !headRef.current) return;
    const dummy = new THREE.Object3D();
    const color = new THREE.Color();
    const palette = ['#2c4f7c', '#9e3f35', '#2a6f56', '#c48f2e', '#4f466e', '#d6d2c9', '#384652', '#a85d38', '#e6e2d8'];
    for (let i = 0; i < count; i++) {
      const x = (((i * 73.17) % 100) / 100 - 0.5) * (lengthM * 0.8);
      const z = (((i * 41.31) % 100) / 100 - 0.5) * (widthM * 0.52);
      dummy.position.set(x, deckY + 0.72, z);
      dummy.updateMatrix();
      bodyRef.current.setMatrixAt(i, dummy.matrix);
      color.set(palette[i % palette.length]);
      bodyRef.current.setColorAt(i, color);
      dummy.position.set(x, deckY + 1.56, z);
      dummy.updateMatrix();
      headRef.current.setMatrixAt(i, dummy.matrix);
    }
    bodyRef.current.instanceMatrix.needsUpdate = true;
    if (bodyRef.current.instanceColor) bodyRef.current.instanceColor.needsUpdate = true;
    headRef.current.instanceMatrix.needsUpdate = true;
  }, [lengthM, widthM, deckY, count]);

  return (
    <group>
      <instancedMesh ref={bodyRef} args={[undefined, undefined, count]} castShadow>
        <cylinderGeometry args={[0.21, 0.24, 1.38, 6]} />
        <meshStandardMaterial roughness={0.85} />
      </instancedMesh>
      <instancedMesh ref={headRef} args={[undefined, undefined, count]} castShadow>
        <sphereGeometry args={[0.18, 6, 6]} />
        <meshStandardMaterial color="#b98967" roughness={0.82} />
      </instancedMesh>
    </group>
  );
}

export function RailwayPlatform({
  startM,
  lengthM,
  widthM,
  zPos,
  roofTone,
  textures,
  dimmed,
}: {
  startM: number;
  lengthM: number;
  widthM: number;
  zPos: number;
  roofTone: 'blue' | 'red';
  textures: StationPbrSet;
  dimmed: boolean;
}) {
  const cx = stationX(startM) + lengthM / 2;
  const op = dimmed ? 0.35 : 1;
  const bayLen = lengthM * 0.24;
  const roofOffsets = [-lengthM * 0.28, 0, lengthM * 0.29];

  return (
    <group position={[cx, 0, zPos]}>
      {/* Main concrete deck */}
      <mesh position={[0, PLATFORM_HEIGHT_M / 2, 0]} castShadow receiveShadow>
        <boxGeometry args={[lengthM, PLATFORM_HEIGHT_M, widthM]} />
        <meshStandardMaterial
          map={textures.concreteDiff}
          normalMap={textures.concreteNor}
          normalScale={new THREE.Vector2(0.75, 0.75)}
          roughnessMap={textures.concreteRough}
          color="#cfc9be"
          roughness={0.88}
          transparent={dimmed}
          opacity={op}
        />
      </mesh>

      {/* Authentic Red & White Striped Platform Coping Wall (Ref #2!) */}
      {[-1, 1].map((side) => (
        <mesh key={`coping-${side}`} position={[0, PLATFORM_HEIGHT_M / 2 - 0.04, side * (widthM / 2 + 0.02)]} receiveShadow>
          <planeGeometry args={[lengthM, PLATFORM_HEIGHT_M - 0.08]} />
          <meshStandardMaterial
            map={textures.copingRedWhite}
            roughness={0.86}
            side={THREE.DoubleSide}
            transparent={dimmed}
            opacity={op}
          />
        </mesh>
      ))}

      {/* Terracotta anti-slip checker blocks + Yellow tactile paving edge bands (Ref #2 & #4!) */}
      {[-1, 1].map((side) => (
        <mesh key={`edge-${side}`} position={[0, PLATFORM_HEIGHT_M + 0.02, side * (widthM / 2 - 1.2)]} rotation={[-Math.PI / 2, 0, side === 1 ? 0 : Math.PI]} receiveShadow>
          <planeGeometry args={[lengthM, 2.4]} />
          <meshStandardMaterial map={textures.pfEdgeTiles} roughness={0.84} transparent={dimmed} opacity={op} />
        </mesh>
      ))}

      {/* Recessed stainless drainage grate along central line */}
      <mesh position={[0, PLATFORM_HEIGHT_M + 0.015, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[lengthM * 0.96, 0.28]} />
        <meshStandardMaterial color="#3c4248" metalness={0.65} roughness={0.45} />
      </mesh>

      {/* REAL CC0 Poly Haven GLTF benches, modular seating & metal trash cans */}
      {!dimmed && (
        <Suspense fallback={null}>
          {[-0.36, -0.18, 0.14, 0.34].map((frac, idx) => (
            <group key={frac} position={[lengthM * frac, PLATFORM_HEIGHT_M, 0]}>
              {idx % 2 === 0 ? (
                <PlatformBench position={[0, 0, -1.8]} />
              ) : (
                <ModularSeating position={[0, 0, -1.8]} />
              )}
              <PlatformBench position={[0, 0, 1.8]} rotationY={Math.PI} />
              <PlatformTrashCan position={[2.8, 0, 1.6]} />
            </group>
          ))}
        </Suspense>
      )}

      {/* Classic yellow-and-black KALYAN JN platform nameboards at both ends */}
      {[-lengthM * 0.42, lengthM * 0.42].map((bx) => (
        <group key={bx} position={[bx, PLATFORM_HEIGHT_M, 0]}>
          {[-2.1, 2.1].map((pz) => (
            <mesh key={pz} position={[0, 1.5, pz]} castShadow>
              <cylinderGeometry args={[0.1, 0.1, 3.0, 6]} />
              <meshStandardMaterial color="#2b3136" metalness={0.5} />
            </mesh>
          ))}
          <mesh position={[0, 2.45, 0]} castShadow>
            <boxGeometry args={[0.25, 1.5, 4.9]} />
            <meshStandardMaterial map={textures.signboard} roughness={0.62} />
          </mesh>
        </group>
      ))}

      {/* Digital LED Train Indicator Board */}
      <mesh position={[0, PLATFORM_HEIGHT_M + 4.0, widthM * 0.25]}>
        <boxGeometry args={[3.9, 1.0, 0.24]} />
        <meshStandardMaterial map={textures.ledBoard} emissiveMap={textures.ledBoard} emissive="#ffffff" emissiveIntensity={0.8} />
      </mesh>

      {/* Open Steel Lattice Truss Roof Shelters */}
      {roofOffsets.map((ox, i) => (
        <PlatformRoof
          key={i}
          xCenter={ox}
          lengthM={bayLen}
          widthM={widthM}
          deckY={PLATFORM_HEIGHT_M}
          tone={roofTone}
          textures={textures}
          dimmed={dimmed}
        />
      ))}

      {!dimmed && <PlatformCrowd lengthM={lengthM} widthM={widthM} deckY={PLATFORM_HEIGHT_M} count={Math.round(lengthM / 10)} />}
    </group>
  );
}