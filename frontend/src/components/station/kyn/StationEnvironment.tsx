import { useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import { SATELLITE_PLANE } from './constants';
import type { StationPbrSet } from './textures';

function NeemTree({ x, z, scale, tint, tex }: { x: number; z: number; scale: number; tint: string; tex: THREE.Texture }) {
  return (
    <group position={[x, 0, z]} scale={[scale, scale, scale]}>
      <mesh position={[0, 1.8, 0]} castShadow><cylinderGeometry args={[0.25, 0.45, 3.6, 6]} /><meshStandardMaterial color="#4a3c30" roughness={0.96} /></mesh>
      {[0, Math.PI / 3, (2 * Math.PI) / 3].map((rot, i) => (
        <mesh key={i} position={[0, 4.4, 0]} rotation={[0, rot, 0]} castShadow receiveShadow>
          <planeGeometry args={[9.4, 6.4]} />
          <meshStandardMaterial map={tex} color={tint} alphaTest={0.4} side={THREE.DoubleSide} roughness={0.88} />
        </mesh>
      ))}
      <mesh position={[0, 5.5, 0]} rotation={[-Math.PI / 2.5, 0, 0.25]} castShadow>
        <planeGeometry args={[9.0, 7.8]} />
        <meshStandardMaterial map={tex} color={tint} alphaTest={0.4} side={THREE.DoubleSide} roughness={0.88} />
      </mesh>
      <mesh position={[0, 6.3, 0]} rotation={[-Math.PI / 2.1, 0, 1.4]} castShadow>
        <planeGeometry args={[7.6, 6.6]} />
        <meshStandardMaterial map={tex} color="#98b47c" alphaTest={0.4} side={THREE.DoubleSide} roughness={0.88} />
      </mesh>
    </group>
  );
}

interface BldgSpec {
  x: number; z: number; w: number; h: number; d: number;
  rotY: number; tint: string; roofColor: string;
}

function UrbanBuilding({ x, z, w, h, d, rotY, tint, roofColor, textures }: BldgSpec & { textures: StationPbrSet }) {
  return (
    <group position={[x, 0, z]} rotation={[0, rotY, 0]}>
      {/* Detailed multi-floor Indian apartment facade with balconies, AC units & weathering */}
      <mesh position={[0, h / 2, 0]} castShadow receiveShadow>
        <boxGeometry args={[w, h, d]} />
        <meshStandardMaterial
          map={textures.urbanFacade}
          color={tint}
          roughness={0.88}
          metalness={0.05}
        />
      </mesh>
      {/* Roof slab + parapet wall */}
      <mesh position={[0, h + 0.16, 0]} receiveShadow>
        <boxGeometry args={[w + 0.36, 0.32, d + 0.36]} />
        <meshStandardMaterial color={roofColor} roughness={0.92} />
      </mesh>
      <mesh position={[0, h + 0.68, d / 2]} castShadow><boxGeometry args={[w + 0.2, 0.82, 0.28]} /><meshStandardMaterial color={tint} roughness={0.92} /></mesh>
      <mesh position={[0, h + 0.68, -d / 2]} castShadow><boxGeometry args={[w + 0.2, 0.82, 0.28]} /><meshStandardMaterial color={tint} roughness={0.92} /></mesh>
      {/* Staircase mumty head-room & black rooftop water tank */}
      <mesh position={[w * 0.2, h + 1.4, -d * 0.15]} castShadow><boxGeometry args={[Math.min(5.2, w * 0.26), 2.3, Math.min(4.6, d * 0.28)]} /><meshStandardMaterial color="#bfb7a8" roughness={0.92} /></mesh>
      <mesh position={[-w * 0.22, h + 1.0, d * 0.12]}><cylinderGeometry args={[0.85, 0.85, 1.4, 8]} /><meshStandardMaterial color="#2a2d30" roughness={0.6} /></mesh>
    </group>
  );
}

export function StationEnvironment({ textures }: { textures: StationPbrSet }) {
  const car1 = useRef<THREE.Group>(null);
  const car2 = useRef<THREE.Group>(null);
  const auto1 = useRef<THREE.Group>(null);

  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    if (car1.current) car1.current.position.x = -210 + ((t * 11) % 420);
    if (car2.current) car2.current.position.x = 210 - ((t * 9.5) % 420);
    if (auto1.current) auto1.current.position.x = -140 + ((t * 7.2) % 360);
  });

  // Dense 48-building Kalyan urban city fabric packed organically across 3 depth tiers (matching Image 2!)
  const buildings: BldgSpec[] = useMemo(() => {
    const palette = ['#ded6c6', '#d2cabd', '#c9c2b6', '#e0dacd', '#d5c9b8', '#c6bfb2', '#cfd1cc', '#dbd2c1'];
    const roofs = ['#6c6860', '#7c6252', '#4d6f8e', '#76726a', '#5f676a', '#857c6c', '#4a6885'];
    const list: BldgSpec[] = [];
    // Deterministic pseudo-random generator for organic city variation
    let seed = 42;
    const rnd = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };

    // Tier 1: dense mid-rise commercial/residential blocks directly behind station
    for (let x = -310; x <= 320; x += 26) {
      if (x > -10 && x < 24) continue; // road gap
      list.push({
        x: x + (rnd() - 0.5) * 8,
        z: -102 - rnd() * 24,
        w: 18 + rnd() * 16,
        h: 9 + rnd() * 16,
        d: 14 + rnd() * 10,
        rotY: (rnd() - 0.5) * 0.14,
        tint: palette[Math.floor(rnd() * palette.length)],
        roofColor: roofs[Math.floor(rnd() * roofs.length)],
      });
    }
    // Tier 2: taller Kalyan apartment towers & complexes across skyline
    for (let x = -320; x <= 340; x += 32) {
      list.push({
        x: x + (rnd() - 0.5) * 12,
        z: -150 - rnd() * 44,
        w: 20 + rnd() * 18,
        h: 14 + rnd() * 24,
        d: 16 + rnd() * 12,
        rotY: (rnd() - 0.5) * 0.12,
        tint: palette[Math.floor(rnd() * palette.length)],
        roofColor: roofs[Math.floor(rnd() * roofs.length)],
      });
    }
    // Tier 3: low distant skyline blocks fading into warm haze
    for (let x = -330; x <= 360; x += 46) {
      list.push({
        x: x + (rnd() - 0.5) * 14,
        z: -215 - rnd() * 40,
        w: 26 + rnd() * 20,
        h: 18 + rnd() * 28,
        d: 18 + rnd() * 12,
        rotY: (rnd() - 0.5) * 0.1,
        tint: palette[Math.floor(rnd() * palette.length)],
        roofColor: roofs[Math.floor(rnd() * roofs.length)],
      });
    }
    // South road perimeter low shops & residential blocks
    for (let x = -220; x <= 260; x += 48) {
      if (x > -80 && x < 90) continue; // open station approach view
      list.push({
        x,
        z: 120 + rnd() * 14,
        w: 24 + rnd() * 14,
        h: 8 + rnd() * 10,
        d: 16 + rnd() * 8,
        rotY: (rnd() - 0.5) * 0.08,
        tint: palette[Math.floor(rnd() * palette.length)],
        roofColor: roofs[Math.floor(rnd() * roofs.length)],
      });
    }
    return list;
  }, []);

  // Rich dense Indian greenery woven throughout the city & station border
  const trees: [number, number, number, string][] = useMemo(() => {
    const t: [number, number, number, string][] = [];
    const greens = ['#6e8c58', '#7d9b66', '#617d4d', '#86a36c', '#5e7a4a'];
    let idx = 0;
    for (let x = -280; x <= 280; x += 28) {
      if (x < -95 || x > 55) t.push([x, -68 - (idx % 3) * 4, 1.3 + (idx % 3) * 0.14, greens[idx % greens.length]]);
      t.push([x + 10, -126 - (idx % 2) * 10, 1.45 + (idx % 3) * 0.12, greens[(idx + 2) % greens.length]]);
      t.push([x + 6, 95 + (idx % 2) * 4, 1.35 + (idx % 3) * 0.15, greens[(idx + 1) % greens.length]]);
      idx++;
    }
    return t;
  }, []);

  return (
    <group>
      {/* Seamless warm earthy olive-urban ground skirt */}
      <mesh position={[0, -0.35, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
        <planeGeometry args={[2800, 2800]} />
        <meshStandardMaterial color="#5e6556" roughness={1} />
      </mesh>
      {/* REAL Esri World Imagery z18 Satellite Orthophoto of Kalyan Junction */}
      <mesh position={[SATELLITE_PLANE.x, -0.18, SATELLITE_PLANE.z]} rotation={[-Math.PI / 2, 0, SATELLITE_PLANE.rotY]} receiveShadow>
        <planeGeometry args={[SATELLITE_PLANE.widthM, SATELLITE_PLANE.heightM]} />
        <meshStandardMaterial map={textures.satellite} roughness={0.98} metalness={0.0} color="#dfdcd2" />
      </mesh>
      {/* Dark weathered asphalt Station Approach Road + Streetlights */}
      <group position={[0, -0.04, 81]}>
        <mesh receiveShadow>
          <boxGeometry args={[740, 0.22, 17]} />
          <meshStandardMaterial map={textures.asphaltDiff} normalMap={textures.asphaltNor} normalScale={new THREE.Vector2(0.8, 0.8)} roughnessMap={textures.asphaltRough} color="#4c4f54" roughness={0.94} />
        </mesh>
        {Array.from({ length: 44 }, (_, i) => (
          <mesh key={i} position={[-310 + i * 14.5, 0.14, 0]}><boxGeometry args={[5.2, 0.04, 0.24]} /><meshStandardMaterial color="#cbc4b6" roughness={0.85} /></mesh>
        ))}
        {[-9.2, 9.2].map((sz) => (
          <mesh key={sz} position={[0, 0.2, sz]} receiveShadow><boxGeometry args={[740, 0.36, 1.8]} /><meshStandardMaterial map={textures.concreteDiff} roughness={0.92} color="#969086" /></mesh>
        ))}
        {/* Streetlight poles along station road */}
        {Array.from({ length: 12 }, (_, i) => {
          const lx = -240 + i * 44;
          return (
            <group key={lx} position={[lx, 0.3, -9.2]}>
              <mesh position={[0, 4.2, 0]}><cylinderGeometry args={[0.1, 0.14, 8.4, 6]} /><meshStandardMaterial color="#4e555c" metalness={0.7} roughness={0.4} /></mesh>
              <mesh position={[0, 8.4, 0.8]}><boxGeometry args={[0.12, 0.12, 1.7]} /><meshStandardMaterial color="#4e555c" metalness={0.7} /></mesh>
            </group>
          );
        })}
        <group ref={car1} position={[-90, 0.55, -3.5]}>
          <mesh castShadow position={[0, 0.35, 0]}><boxGeometry args={[4.4, 0.85, 1.85]} /><meshStandardMaterial color="#e6e8ec" roughness={0.28} metalness={0.5} /></mesh>
          <mesh castShadow position={[-0.2, 1.0, 0]}><boxGeometry args={[2.3, 0.62, 1.6]} /><meshStandardMaterial color="#2c3a48" roughness={0.15} metalness={0.6} /></mesh>
        </group>
        <group ref={car2} position={[80, 0.55, 3.6]}>
          <mesh castShadow position={[0, 0.35, 0]}><boxGeometry args={[4.3, 0.85, 1.82]} /><meshStandardMaterial color="#7d8996" roughness={0.3} metalness={0.55} /></mesh>
          <mesh castShadow position={[0.2, 1.0, 0]}><boxGeometry args={[2.2, 0.6, 1.58]} /><meshStandardMaterial color="#222d38" roughness={0.15} metalness={0.6} /></mesh>
        </group>
        <group ref={auto1} position={[-30, 0.45, -1.6]}>
          <mesh castShadow position={[0, 0.4, 0]}><boxGeometry args={[2.7, 0.72, 1.35]} /><meshStandardMaterial color="#1f2326" roughness={0.5} /></mesh>
          <mesh castShadow position={[-0.1, 1.08, 0]}><boxGeometry args={[2.2, 0.72, 1.3]} /><meshStandardMaterial color="#e3b124" roughness={0.45} /></mesh>
        </group>
      </group>
      {buildings.map((b, i) => <UrbanBuilding key={i} {...b} textures={textures} />)}
      {trees.map(([tx, tz, sc, tint], i) => <NeemTree key={i} x={tx} z={tz} scale={sc} tint={tint} tex={textures.treeCanopy} />)}
    </group>
  );
}