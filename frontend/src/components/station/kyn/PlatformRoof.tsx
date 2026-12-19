import * as THREE from 'three';
import type { StationPbrSet } from './textures';

export function PlatformRoof({
  xCenter,
  lengthM,
  widthM,
  deckY,
  tone,
  textures,
  dimmed,
}: {
  xCenter: number;
  lengthM: number;
  widthM: number;
  deckY: number;
  tone: 'blue' | 'red';
  textures: StationPbrSet;
  dimmed: boolean;
}) {
  const eaveH = 5.6;
  const ridgeLift = 1.95;
  const halfSpan = widthM * 0.58;
  const slopeLen = Math.hypot(halfSpan, ridgeLift);
  const slopeAng = Math.atan2(ridgeLift, halfSpan);
  const trussCol = '#687482';
  const colSpacing = Math.max(12, lengthM / Math.max(2, Math.round(lengthM / 15)));
  const colCount = Math.max(3, Math.floor(lengthM / colSpacing));
  const op = dimmed ? 0.28 : 1;

  return (
    <group position={[xCenter, deckY, 0]}>
      {/* Twin sky-blue/galvanized corrugated metal roof slopes with skylight bays (Ref #1 & #2) */}
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh
            position={[0, eaveH + ridgeLift * 0.5, side * halfSpan * 0.5]}
            rotation={[side * slopeAng, 0, 0]}
            castShadow
            receiveShadow
          >
            <boxGeometry args={[lengthM, 0.14, slopeLen]} />
            <meshStandardMaterial
              map={tone === 'blue' ? textures.skyBlueRoof : textures.corrugatedDiff}
              normalMap={textures.corrugatedNor}
              normalScale={new THREE.Vector2(1.4, 1.4)}
              roughnessMap={textures.corrugatedRough}
              color={tone === 'blue' ? '#a6c4de' : '#ad8980'}
              metalness={0.5}
              roughness={0.48}
              transparent={dimmed}
              opacity={op}
            />
          </mesh>
          {/* Translucent daylight skylight strip set into each roof slope (Ref #2) */}
          <mesh
            position={[0, eaveH + ridgeLift * 0.5 + 0.08, side * halfSpan * 0.44]}
            rotation={[side * slopeAng, 0, 0]}
          >
            <boxGeometry args={[lengthM * 0.88, 0.06, 1.05]} />
            <meshStandardMaterial
              color="#eef6ff"
              emissive="#dceeff"
              emissiveIntensity={0.45}
              roughness={0.22}
              metalness={0.1}
              transparent
              opacity={dimmed ? 0.2 : 0.78}
            />
          </mesh>
          {/* Eave gutter fascia & longitudinal steel purlins underneath */}
          <mesh position={[0, eaveH - 0.12, side * halfSpan]}>
            <boxGeometry args={[lengthM, 0.34, 0.24]} />
            <meshStandardMaterial color={tone === 'blue' ? '#3a6085' : '#63332d'} metalness={0.55} roughness={0.44} transparent={dimmed} opacity={op} />
          </mesh>
          {[0.32, 0.65].map((f) => (
            <mesh
              key={f}
              position={[0, eaveH + ridgeLift * (1 - f) - 0.22, side * halfSpan * f]}
            >
              <boxGeometry args={[lengthM, 0.16, 0.16]} />
              <meshStandardMaterial color={trussCol} metalness={0.72} roughness={0.38} transparent={dimmed} opacity={op} />
            </mesh>
          ))}
        </group>
      ))}

      {/* Central ridge cap */}
      <mesh position={[0, eaveH + ridgeLift + 0.12, 0]}>
        <boxGeometry args={[lengthM, 0.24, 0.72]} />
        <meshStandardMaterial color={tone === 'blue' ? '#33577a' : '#5e2f28'} metalness={0.58} roughness={0.42} transparent={dimmed} opacity={op} />
      </mesh>

      {/* Exposed open steel Fink/Howe roof lattice trusses + columns with black/yellow hazard bases (Ref #2) */}
      {Array.from({ length: colCount + 1 }, (_, i) => {
        const cx = -lengthM / 2 + (i / colCount) * lengthM;
        return (
          <group key={i} position={[cx, 0, 0]}>
            {/* Lower black-and-yellow striped safety column guard (Ref #2!) */}
            <mesh position={[0, 1.05, 0]} castShadow>
              <cylinderGeometry args={[0.31, 0.34, 2.1, 10]} />
              <meshStandardMaterial map={textures.colHazard} roughness={0.62} transparent={dimmed} opacity={op} />
            </mesh>
            {/* Upper steel column shaft */}
            <mesh position={[0, 2.1 + (eaveH - 2.1) / 2, 0]} castShadow>
              <cylinderGeometry args={[0.24, 0.28, eaveH - 2.1, 10]} />
              <meshStandardMaterial color={trussCol} metalness={0.72} roughness={0.36} transparent={dimmed} opacity={op} />
            </mesh>
            {/* Bottom horizontal tie-chord spanning full canopy width */}
            <mesh position={[0, eaveH - 0.18, 0]}>
              <boxGeometry args={[0.22, 0.22, halfSpan * 1.96]} />
              <meshStandardMaterial color={trussCol} metalness={0.75} roughness={0.35} transparent={dimmed} opacity={op} />
            </mesh>
            {/* Diagonal truss webs & central king-post */}
            <mesh position={[0, eaveH + ridgeLift * 0.45, 0]}>
              <boxGeometry args={[0.18, ridgeLift, 0.18]} />
              <meshStandardMaterial color={trussCol} metalness={0.75} roughness={0.35} transparent={dimmed} opacity={op} />
            </mesh>
            {[-1, 1].map((side) => (
              <group key={side}>
                {/* Diagonal knee-brace strut from column to tie beam */}
                <mesh position={[0, eaveH - 1.05, side * halfSpan * 0.28]} rotation={[side * -0.58, 0, 0]}>
                  <boxGeometry args={[0.16, 0.18, halfSpan * 0.62]} />
                  <meshStandardMaterial color={trussCol} metalness={0.75} roughness={0.35} transparent={dimmed} opacity={op} />
                </mesh>
                {/* Internal web diagonal inside roof triangle */}
                <mesh position={[0, eaveH + ridgeLift * 0.3, side * halfSpan * 0.26]} rotation={[side * 0.48, 0, 0]}>
                  <boxGeometry args={[0.13, 0.13, halfSpan * 0.56]} />
                  <meshStandardMaterial color="#83909e" metalness={0.75} roughness={0.35} transparent={dimmed} opacity={op} />
                </mesh>
                {/* Suspended fluorescent/LED tube light fixture */}
                <mesh position={[0, eaveH - 0.42, side * halfSpan * 0.58]}>
                  <boxGeometry args={[2.2, 0.08, 0.16]} />
                  <meshStandardMaterial color="#ffffff" emissive="#fff8df" emissiveIntensity={0.65} />
                </mesh>
              </group>
            ))}
          </group>
        );
      })}
    </group>
  );
}