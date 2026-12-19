import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { Environment, OrbitControls } from '@react-three/drei';
import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib';
import { Accessibility, AlertTriangle, CheckCircle2, Compass, Footprints, Layers, Minus, Plus, RotateCcw } from 'lucide-react';
import { KYN_COACHES, classifyRisk, formatDuration } from '../../data/fogmodeData';
import { useJourney } from '../../context/JourneyContext';
import {
  BRIDGE_DECK_Y_M,
  CAMERA_HOME,
  FOB_SPECS,
  PF_SPECS,
  PF_Z_MAP,
  PLATFORM_HEIGHT_M,
  TRACK_PAIR_ZS,
  stationX,
} from './kyn/constants';
import { useStationPbrTextures } from './kyn/textures';
import { StationEnvironment } from './kyn/StationEnvironment';
import { StationBuilding } from './kyn/StationBuilding';
import { RailwayTrack } from './kyn/RailwayTrack';
import { RailwayPlatform } from './kyn/RailwayPlatform';
import { Footbridge } from './kyn/Footbridge';
import { TrainCoach } from './kyn/TrainCoach';
import { NavigationRoute } from './kyn/NavigationRoute';
import { PlatformLabels } from './kyn/PlatformLabels';
import { GlbAssetLayer } from './kyn/GlbAssetLayer';

export interface CameraTarget {
  position: [number, number, number];
  target: [number, number, number];
  token: number;
}

type FloorMode = 'both' | 'ground' | 'bridge';

function CameraController({
  controlsRef,
  goal,
}: {
  controlsRef: React.RefObject<OrbitControlsImpl | null>;
  goal: CameraTarget | null;
}) {
  const { camera } = useThree();
  const activeGoal = useRef<{ pos: THREE.Vector3; tgt: THREE.Vector3 } | null>(null);
  const lastToken = useRef<number>(-1);

  useEffect(() => {
    if (goal && goal.token !== lastToken.current) {
      lastToken.current = goal.token;
      activeGoal.current = {
        pos: new THREE.Vector3(...goal.position),
        tgt: new THREE.Vector3(...goal.target),
      };
    }
  }, [goal]);

  useEffect(() => {
    const controls = controlsRef.current;
    if (!controls) return;
    const stop = () => { activeGoal.current = null; };
    controls.addEventListener('start', stop);
    return () => controls.removeEventListener('start', stop);
  }, [controlsRef]);

  useFrame((_, delta) => {
    const g = activeGoal.current;
    const controls = controlsRef.current;
    if (!g || !controls) return;
    const step = Math.min(1, delta * 3.8);
    camera.position.lerp(g.pos, step);
    controls.target.lerp(g.tgt, step);
    controls.update();
    if (camera.position.distanceTo(g.pos) < 0.8 && controls.target.distanceTo(g.tgt) < 0.8) {
      activeGoal.current = null;
    }
  });

  return null;
}

function KalyanPhotorealisticScene({
  controlsRef,
  cameraGoal,
  floorMode,
  playing,
}: {
  controlsRef: React.RefObject<OrbitControlsImpl | null>;
  cameraGoal: CameraTarget | null;
  floorMode: FloorMode;
  playing: boolean;
}) {
  const textures = useStationPbrTextures();
  const { inboundPlatform, outboundPlatform, inboundCoach, outboundCoach, transfer } = useJourney();

  const fromKey = inboundPlatform === '1' || inboundPlatform === '1A' ? '1A' : inboundPlatform === '3' || inboundPlatform === '2' ? '2' : inboundPlatform === '5' || inboundPlatform === '4' ? '4' : '7';
  const toKey = outboundPlatform === '1' || outboundPlatform === '1A' ? '1A' : outboundPlatform === '3' || outboundPlatform === '2' ? '2' : outboundPlatform === '5' || outboundPlatform === '4' ? '4' : '7';

  const fromCoach = KYN_COACHES.find((c) => c.code === inboundCoach) ?? KYN_COACHES[6];
  const toCoach = KYN_COACHES.find((c) => c.code === outboundCoach) ?? KYN_COACHES[7];
  const sameIsland = fromKey === toKey;
  const useCentral = Math.abs(fromCoach.positionMeters - 330) + Math.abs(toCoach.positionMeters - 330) <= Math.abs(fromCoach.positionMeters - 155) + Math.abs(toCoach.positionMeters - 155);
  const activeFobId = sameIsland ? '' : useCentral ? 'central' : 'west';
  const fobM = useCentral ? 330 : 155;
  const fobX = stationX(fobM);
  const accessOff = transfer.usesLift ? -4.4 : 11.2;
  const sx = stationX(fromCoach.positionMeters) * 0.86 + 10;
  const ex = stationX(toCoach.positionMeters) * 0.86 + 10;
  const sz = PF_Z_MAP[fromKey];
  const ez = PF_Z_MAP[toKey];

  // Strictly walkable route: platform deck -> stairs/lift -> bridge deck -> stairs/lift -> target platform
  const routePoints = useMemo(() => {
    const py = PLATFORM_HEIGHT_M + 0.55;
    const by = BRIDGE_DECK_Y_M + 0.72;
    if (sameIsland) {
      return [new THREE.Vector3(sx, py, sz), new THREE.Vector3(ex, py, ez)];
    }
    return [
      new THREE.Vector3(sx, py, sz),
      new THREE.Vector3(fobX + accessOff, py, sz),
      new THREE.Vector3(fobX + (transfer.usesLift ? -2.2 : 0), by, sz),
      new THREE.Vector3(fobX, by, sz),
      new THREE.Vector3(fobX, by, ez),
      new THREE.Vector3(fobX + (transfer.usesLift ? -2.2 : 0), by, ez),
      new THREE.Vector3(fobX + accessOff, py, ez),
      new THREE.Vector3(ex, py, ez),
    ];
  }, [sx, ex, sz, ez, sameIsland, fobX, accessOff, transfer.usesLift]);

  return (
    <>
      {/* Daylight sky & realistic Mumbai atmospheric perspective */}
      <color attach="background" args={['#c4d6e8']} />
      <fog attach="fog" args={['#d8e1ea', 260, 740]} />

      {/* Real Poly Haven clear-sky train-track HDRI environment lighting & reflections */}
      <Environment files="/textures/env_train_clear_1k.hdr" environmentIntensity={0.82} />

      <hemisphereLight args={['#e8f1fb', '#8e8473', 0.95]} />
      <directionalLight
        position={[190, 240, 165]}
        intensity={2.65}
        color="#fff3db"
        castShadow
        shadow-mapSize-width={2048}
        shadow-mapSize-height={2048}
        shadow-camera-left={-310}
        shadow-camera-right={310}
        shadow-camera-top={210}
        shadow-camera-bottom={-210}
        shadow-camera-near={50}
        shadow-camera-far={720}
        shadow-bias={-0.0005}
      />
      <directionalLight position={[-170, 95, -140]} intensity={0.55} color="#b5d0ed" />

      <CameraController controlsRef={controlsRef} goal={cameraGoal} />

      {/* 1. REAL Kalyan Junction Esri Satellite Ground + urban skyline + botanical trees */}
      <StationEnvironment textures={textures} />

      {/* 2. Authentic Kalyan Junction West architectural booking hall */}
      <StationBuilding textures={textures} />

      {/* 3. Broad-gauge ballasted tracks + OHE steel portal gantries & wires */}
      {TRACK_PAIR_ZS.map((tz) => (
        <RailwayTrack key={tz} zCenter={tz} textures={textures} />
      ))}

      {/* 4. Real-scale brushed-concrete island platforms + corrugated metal roofs + signage + crowd */}
      {PF_SPECS.map((pf) => (
        <RailwayPlatform
          key={pf.id}
          startM={pf.startM}
          lengthM={pf.lengthM}
          widthM={pf.widthM}
          zPos={pf.z}
          roofTone={pf.roofTone}
          textures={textures}
          dimmed={floorMode === 'bridge'}
        />
      ))}

      {/* 5. Detailed multi-car Indian Railways Express rakes (WAP-7 loco + LHB blue/white & red/white) */}
      <TrainCoach zPos={sz + 9.8} livery="icf_blue" selectedCoach={inboundCoach} textures={textures} dimmed={floorMode === 'bridge'} />
      <TrainCoach zPos={ez - 9.8} livery="lhb_red" selectedCoach={outboundCoach} textures={textures} dimmed={floorMode === 'bridge'} />
      <TrainCoach zPos={63.1} livery="emu" selectedCoach="" textures={textures} dimmed={floorMode === 'bridge'} coachCount={10} offsetX={24} />

      {/* 6. All 3 real riveted Pratt/Warren steel truss Foot Over Bridges with stairs & glass lifts */}
      {FOB_SPECS.map((fob) => (
        <Footbridge
          key={fob.id}
          meters={fob.meters}
          widthM={fob.widthM}
          highlight={fob.id === activeFobId}
          useLift={transfer.usesLift}
          dimmed={floorMode === 'ground'}
          textures={textures}
        />
      ))}

      {/* 7. Optional drop-in custom GLB architectural assets if placed in frontend/public/models/ */}
      <GlbAssetLayer url="/models/station.glb" position={[0, 0, 0]} scale={1} />
      <GlbAssetLayer url="/models/train.glb" position={[0, 0.3, sz + 9.8]} scale={1} />

      {/* 8. Glowing walkable transfer navigation ribbon */}
      <NavigationRoute points={routePoints} playing={playing} />

      {/* 9. Clean FogMode floating platform, bridge, origin & destination labels */}
      <PlatformLabels
        startPos={[sx, PLATFORM_HEIGHT_M, sz]}
        endPos={[ex, PLATFORM_HEIGHT_M, ez]}
        startLabel={`You are here · PF ${inboundPlatform} (${inboundCoach})`}
        endLabel={`Platform ${outboundPlatform} (${outboundCoach})`}
        inboundKey={fromKey}
        outboundKey={toKey}
        activeFobId={activeFobId}
      />

      <OrbitControls
        ref={controlsRef}
        makeDefault
        target={CAMERA_HOME.target}
        enableDamping
        dampingFactor={0.07}
        enablePan
        maxPolarAngle={Math.PI * 0.46}
        minDistance={24}
        maxDistance={460}
      />
    </>
  );
}

export function KynStation3D({
  cameraGoal,
  onSwitchTo2D,
}: {
  cameraGoal: CameraTarget | null;
  onSwitchTo2D?: () => void;
}) {
  const { profile, setProfile, transfer, bufferSec } = useJourney();
  const controlsRef = useRef<OrbitControlsImpl | null>(null);
  const [internalGoal, setInternalGoal] = useState<CameraTarget | null>(null);
  const [floorMode, setFloorMode] = useState<FloorMode>('both');
  const [playing, setPlaying] = useState(true);
  const risk = classifyRisk(bufferSec);

  const activeGoal = useMemo(() => {
    if (!cameraGoal && !internalGoal) return null;
    if (!cameraGoal) return internalGoal;
    if (!internalGoal) return cameraGoal;
    return cameraGoal.token >= internalGoal.token ? cameraGoal : internalGoal;
  }, [cameraGoal, internalGoal]);

  const bumpGoal = (position: [number, number, number], target: [number, number, number]) => {
    setInternalGoal({ position, target, token: Date.now() });
  };

  const zoomBy = (factor: number) => {
    const c = controlsRef.current;
    if (!c) return;
    const dir = c.object.position.clone().sub(c.target).multiplyScalar(factor);
    bumpGoal(
      [c.target.x + dir.x, Math.max(12, c.target.y + dir.y), c.target.z + dir.z],
      [c.target.x, c.target.y, c.target.z],
    );
  };

  const stepFree = profile.avoidStairs || profile.mobility === 'WHEELCHAIR';

  return (
    <div
      className="station-3d-wrap"
      style={{
        height: 'clamp(460px, 59vh, 590px)',
        borderRadius: 16,
        borderColor: '#cbd5df',
        boxShadow: '0 14px 36px rgba(10,32,25,0.14)',
      }}
    >
      {/* Top-left floating frosted status pills */}
      <div className="station-3d-hud">
        <span className="fm-pill" style={{ background: 'rgba(232,246,236,0.95)', color: '#145c46', border: '1px solid #b8ddc8', backdropFilter: 'blur(8px)', boxShadow: '0 3px 10px rgba(0,0,0,0.08)' }}>
          <CheckCircle2 size={12} /> Esri Satellite + PBR · Route unverified
        </span>
        <span className="fm-pill" style={{ background: 'rgba(255,244,225,0.95)', color: risk.color, border: `1px solid ${risk.color}33`, backdropFilter: 'blur(8px)', boxShadow: '0 3px 10px rgba(0,0,0,0.08)' }}>
          <AlertTriangle size={12} /> {risk.label} ({formatDuration(bufferSec)} buffer)
        </span>
      </div>

      {/* Top-right compass rose */}
      <div style={{ position: 'absolute', top: 12, right: 12, zIndex: 7, width: 38, height: 38, borderRadius: '50%', background: 'rgba(38,46,54,0.84)', color: '#fff', display: 'grid', placeItems: 'center', fontSize: 10, fontWeight: 800, boxShadow: '0 4px 12px rgba(0,0,0,0.22)', border: '1px solid rgba(255,255,255,0.2)' }}>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', lineHeight: 1 }}>
          <span style={{ color: '#f87171', fontSize: 9 }}>▲</span>
          <span>N</span>
        </div>
      </div>

      {/* Left vertical control rail + view toggles */}
      <div style={{ position: 'absolute', left: 12, bottom: 14, zIndex: 7, display: 'grid', gap: 6 }}>
        <div style={{ display: 'flex', flexDirection: 'column', width: 34, borderRadius: 10, background: 'rgba(255,255,255,0.95)', border: '1px solid rgba(15,35,55,0.14)', overflow: 'hidden', boxShadow: '0 6px 16px rgba(0,0,0,0.16)' }}>
          <button type="button" title="Zoom in" onClick={() => zoomBy(0.72)} style={{ height: 31, border: 0, background: 'transparent', cursor: 'pointer', display: 'grid', placeItems: 'center', color: '#1e293b' }}><Plus size={14} /></button>
          <div style={{ height: 1, background: '#e2e8f0' }} />
          <button type="button" title="Zoom out" onClick={() => zoomBy(1.35)} style={{ height: 31, border: 0, background: 'transparent', cursor: 'pointer', display: 'grid', placeItems: 'center', color: '#1e293b' }}><Minus size={14} /></button>
          <div style={{ height: 1, background: '#e2e8f0' }} />
          <button type="button" title="Reset aerial overview" onClick={() => bumpGoal(CAMERA_HOME.position, CAMERA_HOME.target)} style={{ height: 31, border: 0, background: 'transparent', cursor: 'pointer', display: 'grid', placeItems: 'center', color: '#1e293b' }}><RotateCcw size={13} /></button>
          <div style={{ height: 1, background: '#e2e8f0' }} />
          <button type="button" title="Play / Pause route animation" onClick={() => setPlaying((p) => !p)} style={{ height: 31, border: 0, background: 'transparent', cursor: 'pointer', display: 'grid', placeItems: 'center', color: playing ? '#2458f0' : '#64748b' }}><Compass size={13} /></button>
        </div>

        {onSwitchTo2D && (
          <button type="button" className="hud-chip" onClick={onSwitchTo2D} style={{ fontSize: 11, boxShadow: '0 4px 12px rgba(0,0,0,0.14)', textAlign: 'left' }}>
            2D View
          </button>
        )}
        <button
          type="button"
          className={stepFree ? 'hud-chip hud-chip--active' : 'hud-chip'}
          style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 11, background: stepFree ? '#2458f0' : 'rgba(255,255,255,0.95)', borderColor: stepFree ? '#2458f0' : 'rgba(15,35,55,0.14)', boxShadow: '0 4px 12px rgba(0,0,0,0.14)' }}
          onClick={() => setProfile({ ...profile, avoidStairs: !profile.avoidStairs })}
        >
          <Accessibility size={12} /> Accessibility
        </button>
        <button
          type="button"
          className="hud-chip"
          style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 11, boxShadow: '0 4px 12px rgba(0,0,0,0.14)' }}
          onClick={() => setFloorMode((f) => (f === 'both' ? 'ground' : f === 'ground' ? 'bridge' : 'both'))}
        >
          <Layers size={12} /> {floorMode === 'both' ? 'Ground / Bridge' : floorMode === 'ground' ? 'Ground only' : 'Bridge only'}
        </button>
      </div>

      {/* Bottom-right route summary pill */}
      <div style={{ position: 'absolute', right: 12, bottom: 14, zIndex: 7, display: 'inline-flex', alignItems: 'center', gap: 8, padding: '7px 12px', borderRadius: 999, background: 'rgba(18,28,36,0.86)', color: '#f8fafc', fontSize: 11, fontWeight: 600, backdropFilter: 'blur(8px)', boxShadow: '0 6px 18px rgba(0,0,0,0.22)' }}>
        <Footprints size={12} color="#60a5fa" />
        <span>Walk {transfer.walkDistanceM}m via {transfer.fobName}</span>
        <span style={{ opacity: 0.6 }}>·</span>
        <span>{formatDuration(transfer.guidedTotalSec)}</span>
      </div>

      <Suspense fallback={<div style={{ display: 'grid', placeItems: 'center', height: '100%', fontSize: 13, color: '#334155', background: '#d7e3ee' }}>Loading real Kalyan Junction satellite & PBR 3D textures…</div>}>
        <Canvas
          shadows="percentage"
          camera={{ position: CAMERA_HOME.position, fov: 38, near: 1.0, far: 2600 }}
          dpr={[1, 2]}
          gl={{ antialias: true, toneMapping: THREE.ACESFilmicToneMapping, toneMappingExposure: 1.06 }}
        >
          <KalyanPhotorealisticScene controlsRef={controlsRef} cameraGoal={activeGoal} floorMode={floorMode} playing={playing} />
        </Canvas>
      </Suspense>
    </div>
  );
}