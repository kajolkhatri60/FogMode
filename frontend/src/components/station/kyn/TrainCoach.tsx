import { useMemo } from 'react';
import * as THREE from 'three';
import { KYN_COACHES } from '../../../data/stationModel';
import { COACH_H_M, COACH_LEN_M, COACH_W_M, stationX } from './constants';
import type { StationPbrSet } from './textures';

function createRoofArchGeo(length: number, width: number): THREE.ExtrudeGeometry {
  const hw = width / 2;
  const s = new THREE.Shape();
  s.moveTo(-hw, 0);
  s.lineTo(hw, 0);
  s.quadraticCurveTo(hw * 0.92, 0.72, 0, 0.78);
  s.quadraticCurveTo(-hw * 0.92, 0.72, -hw, 0);
  s.closePath();
  const geo = new THREE.ExtrudeGeometry(s, { depth: length, bevelEnabled: false });
  geo.center();
  geo.rotateY(Math.PI / 2);
  return geo;
}

function FiatBogie({ x }: { x: number }) {
  return (
    <group position={[x, 0.54, 0]}>
      <mesh><boxGeometry args={[3.0, 0.42, 2.25]} /><meshStandardMaterial color="#1d2227" roughness={0.65} metalness={0.55} /></mesh>
      {[-1.12, 1.12].map((sz) => (
        <group key={sz}>
          <mesh position={[0, -0.04, sz]}><boxGeometry args={[3.25, 0.34, 0.18]} /><meshStandardMaterial color="#2f363d" roughness={0.6} metalness={0.62} /></mesh>
          {[-0.3, 0.3].map((sx) => (
            <mesh key={sx} position={[sx, 0.14, sz]}><cylinderGeometry args={[0.17, 0.17, 0.4, 8]} /><meshStandardMaterial color="#4a525a" roughness={0.5} metalness={0.68} /></mesh>
          ))}
        </group>
      ))}
      {[-1.02, 1.02].map((wx) => [-0.86, 0.86].map((wz) => (
        <mesh key={`${wx}-${wz}`} position={[wx, -0.1, wz]} rotation={[Math.PI / 2, 0, 0]}>
          <cylinderGeometry args={[0.47, 0.47, 0.19, 14]} />
          <meshStandardMaterial color="#444c54" metalness={0.85} roughness={0.28} />
        </mesh>
      )))}
    </group>
  );
}

export function TrainCoach({
  zPos, livery, selectedCoach, textures, dimmed, coachCount = 12, offsetX = 10,
}: {
  zPos: number; livery: 'icf_blue' | 'lhb_red' | 'emu'; selectedCoach: string;
  textures: StationPbrSet; dimmed: boolean; coachCount?: number; offsetX?: number;
}) {
  const roofGeo = useMemo(() => createRoofArchGeo(COACH_LEN_M, COACH_W_M), []);
  const sideTex = livery === 'icf_blue' ? textures.icfBlueSide : livery === 'lhb_red' ? textures.lhbRedSide : textures.emuMumbaiSide;
  const bodyCore = livery === 'icf_blue' ? '#164d8c' : livery === 'lhb_red' ? '#c82628' : '#d6d2cc';
  const roofColor = livery === 'icf_blue' ? '#56789c' : livery === 'lhb_red' ? '#8c949c' : '#8f908e';
  const endTint = livery === 'icf_blue' ? '#123e73' : livery === 'lhb_red' ? '#b82022' : '#6c2a66';
  const op = dimmed ? 0.28 : 1;
  const bodyH = COACH_H_M - 1.32;
  const coaches = KYN_COACHES.slice(0, coachCount);

  return (
    <group position={[0, 0.28, zPos]}>
      {coaches.map((coach, i) => {
        const x = stationX(coach.positionMeters) * 0.86 + offsetX;
        const isLoco = i === 0 && livery !== 'emu';
        const isSel = selectedCoach !== '' && coach.code === selectedCoach;
        if (isLoco) {
          return (
            <group key={coach.code} position={[x - 1.5, 0, 0]}>
              <mesh position={[0, 2.38, 0]} castShadow receiveShadow><boxGeometry args={[20.4, 3.15, 3.22]} /><meshStandardMaterial color="#e6e6e2" roughness={0.38} metalness={0.25} transparent={dimmed} opacity={op} /></mesh>
              <mesh position={[0, 1.92, 0]}><boxGeometry args={[20.5, 0.56, 3.26]} /><meshStandardMaterial color="#a82424" roughness={0.42} metalness={0.22} /></mesh>
              {[-1, 1].map((side) => (
                <mesh key={side} position={[side * 10.25, 2.32, 0]} rotation={[0, side === 1 ? Math.PI / 2 : -Math.PI / 2, 0]}>
                  <planeGeometry args={[3.22, 3.1]} />
                  <meshStandardMaterial map={textures.wap7Front} roughness={0.34} metalness={0.25} />
                </mesh>
              ))}
              {[-5.2, 5.2].map((px, idx) => (
                <group key={px} position={[px, 3.95, 0]}>
                  <mesh position={[0, idx === 0 ? 0.72 : 0.25, 0]} rotation={[0, 0, idx === 0 ? 0.55 : 0.05]}><boxGeometry args={[2.1, 0.12, 0.14]} /><meshStandardMaterial color="#3c444c" metalness={0.82} roughness={0.28} /></mesh>
                  {idx === 0 && <mesh position={[0.42, 1.48, 0]}><boxGeometry args={[0.16, 0.1, 1.85]} /><meshStandardMaterial color="#2a3036" metalness={0.85} /></mesh>}
                </group>
              ))}
              <FiatBogie x={-6.4} />
              <FiatBogie x={6.4} />
            </group>
          );
        }
        return (
          <group key={coach.code} position={[x, 0, 0]}>
            <mesh position={[0, 0.96 + bodyH / 2, 0]} castShadow receiveShadow><boxGeometry args={[COACH_LEN_M, bodyH, COACH_W_M - 0.08]} /><meshStandardMaterial color={bodyCore} roughness={0.44} metalness={0.22} transparent={dimmed} opacity={op} /></mesh>
            <mesh geometry={roofGeo} position={[0, 0.96 + bodyH + 0.36, 0]} castShadow receiveShadow><meshStandardMaterial color={roofColor} roughness={0.48} metalness={0.35} transparent={dimmed} opacity={op} /></mesh>
            {[-1, 1].map((side) => (
              <mesh key={side} position={[0, 0.96 + bodyH / 2, side * (COACH_W_M / 2 + 0.02)]} rotation={[0, side === 1 ? 0 : Math.PI, 0]}>
                <planeGeometry args={[COACH_LEN_M, bodyH]} />
                <meshStandardMaterial map={sideTex} roughness={0.32} metalness={0.2} transparent={dimmed} opacity={op} />
              </mesh>
            ))}
            {[-5.6, 5.6].map((hx) => (
              <mesh key={hx} position={[hx, 0.96 + bodyH + 0.82, 0]}><boxGeometry args={[3.4, 0.34, 1.85]} /><meshStandardMaterial color="#adb4bd" roughness={0.55} metalness={0.36} /></mesh>
            ))}
            {isSel && (
              <mesh position={[0, 0.96 + bodyH + 1.08, 0]}><boxGeometry args={[COACH_LEN_M - 2, 0.24, 2.1]} /><meshStandardMaterial color="#facc15" emissive="#f59e0b" emissiveIntensity={0.85} /></mesh>
            )}
            <mesh position={[COACH_LEN_M / 2 + 0.55, 2.24, 0]}><boxGeometry args={[1.1, 2.48, 1.85]} /><meshStandardMaterial color="#23282e" roughness={0.88} /></mesh>
            <mesh position={[0, 0.72, 0]}><boxGeometry args={[10.8, 0.56, 2.22]} /><meshStandardMaterial color="#20252b" roughness={0.75} metalness={0.44} /></mesh>
            <FiatBogie x={-7.1} />
            <FiatBogie x={7.1} />
            {[-1, 1].map((es) => (
              <mesh key={es} position={[es * (COACH_LEN_M / 2 + 0.02), 0.96 + bodyH / 2, 0]}><boxGeometry args={[0.08, bodyH, COACH_W_M - 0.08]} /><meshStandardMaterial color={endTint} roughness={0.5} /></mesh>
            ))}
          </group>
        );
      })}
    </group>
  );
}