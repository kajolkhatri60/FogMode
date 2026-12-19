import * as THREE from 'three';
import { BRIDGE_DECK_Y_M, PF_Z_MAP, PLATFORM_HEIGHT_M, stationX } from './constants';
import { Staircase } from './Staircase';
import { Elevator } from './Elevator';
import type { StationPbrSet } from './textures';

export function Footbridge({
  meters,
  widthM = 5.4,
  highlight,
  useLift,
  dimmed,
  textures,
}: {
  meters: number;
  widthM?: number;
  highlight: boolean;
  useLift: boolean;
  dimmed: boolean;
  textures: StationPbrSet;
}) {
  const x = stationX(meters);
  const zMin = -32;
  const zMax = 55;
  const spanZ = zMax - zMin;
  const zCenter = (zMin + zMax) / 2;
  const trussH = 3.9;
  const bays = 15;
  const bayLen = spanZ / bays;
  // Brighter engineered galvanized steel matching real drone photography (Image 2!)
  const steelFrame = highlight ? '#5f7287' : '#6c7a88';
  const op = dimmed ? 0.22 : 1;

  return (
    <group position={[x, 0, 0]}>
      {/* Textured concrete-over-steel bridge deck */}
      <mesh position={[0, BRIDGE_DECK_Y_M, zCenter]} castShadow receiveShadow>
        <boxGeometry args={[widthM, 0.58, spanZ]} />
        <meshStandardMaterial
          map={textures.concreteDiff}
          color={highlight ? '#dde7f7' : '#adb3b8'}
          roughness={0.82}
          metalness={0.28}
          transparent={dimmed}
          opacity={op}
        />
      </mesh>

      {/* Galvanized Pratt/Warren steel side trusses + transparent wire-mesh safety fencing */}
      {[-widthM / 2, widthM / 2].map((sx) => (
        <group key={sx}>
          <mesh position={[sx, BRIDGE_DECK_Y_M + trussH, zCenter]}>
            <boxGeometry args={[0.36, 0.34, spanZ]} />
            <meshStandardMaterial color={steelFrame} metalness={0.74} roughness={0.34} transparent={dimmed} opacity={op} />
          </mesh>
          <mesh position={[sx, BRIDGE_DECK_Y_M + 0.42, zCenter]}>
            <boxGeometry args={[0.34, 0.34, spanZ]} />
            <meshStandardMaterial color={steelFrame} metalness={0.74} roughness={0.34} transparent={dimmed} opacity={op} />
          </mesh>
          <mesh position={[sx, BRIDGE_DECK_Y_M + 1.95, zCenter]} rotation={[0, Math.PI / 2, 0]}>
            <planeGeometry args={[spanZ, 2.75]} />
            <meshStandardMaterial
              map={textures.fobWiremesh}
              transparent
              alphaTest={0.2}
              side={THREE.DoubleSide}
              metalness={0.68}
              roughness={0.42}
              opacity={dimmed ? 0.16 : 0.78}
            />
          </mesh>
          {Array.from({ length: bays + 1 }, (_, i) => (
            <mesh key={i} position={[sx, BRIDGE_DECK_Y_M + trussH / 2, zMin + i * bayLen]}>
              <boxGeometry args={[0.28, trussH, 0.28]} />
              <meshStandardMaterial color={steelFrame} metalness={0.74} roughness={0.35} transparent={dimmed} opacity={op} />
            </mesh>
          ))}
          {Array.from({ length: bays }, (_, i) => {
            const zc = zMin + (i + 0.5) * bayLen;
            const dLen = Math.hypot(bayLen, trussH);
            const ang = Math.atan2(trussH, bayLen);
            return (
              <group key={i} position={[sx, BRIDGE_DECK_Y_M + trussH / 2, zc]}>
                <mesh rotation={[ang, 0, 0]}><boxGeometry args={[0.16, 0.16, dLen]} /><meshStandardMaterial color="#7d8a96" metalness={0.72} transparent={dimmed} opacity={op} /></mesh>
                <mesh rotation={[-ang, 0, 0]}><boxGeometry args={[0.16, 0.16, dLen]} /><meshStandardMaterial color="#7d8a96" metalness={0.72} transparent={dimmed} opacity={op} /></mesh>
              </group>
            );
          })}
        </group>
      ))}

      {/* Overhead transverse roof tie-beams */}
      {Array.from({ length: bays + 1 }, (_, i) => (
        <mesh key={`tie-${i}`} position={[0, BRIDGE_DECK_Y_M + trussH, zMin + i * bayLen]}>
          <boxGeometry args={[widthM, 0.24, 0.24]} />
          <meshStandardMaterial color={steelFrame} metalness={0.74} roughness={0.36} transparent={dimmed} opacity={op} />
        </mesh>
      ))}

      {/* Weathered corrugated steel-blue pitched FOB canopy (natural matte, not neon!) */}
      {[-1, 1].map((side) => (
        <mesh
          key={side}
          position={[side * (widthM * 0.29), BRIDGE_DECK_Y_M + trussH + 0.62, zCenter]}
          rotation={[0, 0, side * -0.26]}
          castShadow
        >
          <boxGeometry args={[widthM * 0.66, 0.16, spanZ + 0.8]} />
          <meshStandardMaterial
            map={textures.skyBlueRoof}
            color={highlight ? '#a6c6e3' : '#aebfc9'}
            metalness={0.42}
            roughness={0.5}
            transparent={dimmed}
            opacity={dimmed ? 0.16 : 0.92}
          />
        </mesh>
      ))}

      {/* Concrete-framed Lift/Stair Head Tower at outer south end (matching Image 2!) */}
      <group position={[0, 0, zMax + 2.4]}>
        <mesh position={[0, (BRIDGE_DECK_Y_M + trussH + 1.8) / 2, 0]} castShadow receiveShadow>
          <boxGeometry args={[widthM + 1.8, BRIDGE_DECK_Y_M + trussH + 1.8, 4.6]} />
          <meshStandardMaterial map={textures.plasterDiff} color="#d6cfc2" roughness={0.88} transparent={dimmed} opacity={op} />
        </mesh>
        {[3.2, 7.6].map((wy) => (
          <mesh key={wy} position={[0, wy, 2.34]}>
            <boxGeometry args={[widthM * 0.62, 2.2, 0.12]} />
            <meshStandardMaterial color="#273442" roughness={0.2} metalness={0.62} />
          </mesh>
        ))}
        <mesh position={[0, BRIDGE_DECK_Y_M + trussH + 2.0, 0]}>
          <boxGeometry args={[widthM + 2.2, 0.48, 5.0]} />
          <meshStandardMaterial color="#9e978b" roughness={0.9} />
        </mesh>
      </group>

      {/* Bolted steel H-columns on concrete footings + Covered Staircases + Glazed Lifts */}
      {Object.values(PF_Z_MAP).map((pz, i) => (
        <group key={i}>
          <mesh position={[0, PLATFORM_HEIGHT_M + 0.45, pz]} castShadow>
            <boxGeometry args={[1.6, 0.9, 1.6]} />
            <meshStandardMaterial color="#8b8479" roughness={0.94} transparent={dimmed} opacity={op} />
          </mesh>
          {[-0.65, 0.65].map((oz) => (
            <mesh key={oz} position={[0, BRIDGE_DECK_Y_M / 2, pz + oz]} castShadow>
              <boxGeometry args={[0.48, BRIDGE_DECK_Y_M, 0.48]} />
              <meshStandardMaterial color={steelFrame} metalness={0.74} roughness={0.36} transparent={dimmed} opacity={op} />
            </mesh>
          ))}
          <Staircase
            xOffset={widthM / 2 + 0.35}
            zLocal={pz}
            deckY={PLATFORM_HEIGHT_M}
            bridgeY={BRIDGE_DECK_Y_M}
            highlight={highlight && !useLift}
            dimmed={dimmed}
          />
          <mesh
            position={[widthM / 2 + 5.6, (PLATFORM_HEIGHT_M + BRIDGE_DECK_Y_M) / 2 + 2.85, pz]}
            rotation={[0, 0, -Math.atan2(BRIDGE_DECK_Y_M - PLATFORM_HEIGHT_M, 10.5)]}
            castShadow
          >
            <boxGeometry args={[12.8, 0.16, 3.2]} />
            <meshStandardMaterial
              map={textures.skyBlueRoof}
              color="#a4c4e0"
              metalness={0.38}
              roughness={0.48}
              transparent={dimmed}
              opacity={dimmed ? 0.18 : 0.9}
            />
          </mesh>
          <Elevator
            xOffset={-widthM / 2 - 1.65}
            zLocal={pz}
            deckY={PLATFORM_HEIGHT_M}
            bridgeY={BRIDGE_DECK_Y_M}
            highlight={highlight && useLift}
            dimmed={dimmed}
          />
        </group>
      ))}
    </group>
  );
}