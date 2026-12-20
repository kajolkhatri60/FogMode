import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { Environment, Lightformer, Line, OrbitControls } from '@react-three/drei';
import { Component, ReactNode, Suspense, useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import './GlobeTrainScene.css';

class CanvasErrorBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { hasError: boolean }> {
  state = { hasError: false };
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    return this.state.hasError ? this.props.fallback : this.props.children;
  }
}

const GLOBE_RADIUS = 1.54;

function createGlobeTexture(): THREE.CanvasTexture {
  const w = 2048;
  const h = 1024;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d')!;

  const oceanGrad = ctx.createLinearGradient(0, 0, 0, h);
  oceanGrad.addColorStop(0, '#f5f8f9');
  oceanGrad.addColorStop(0.5, '#e7edf0');
  oceanGrad.addColorStop(1, '#f0f4f6');
  ctx.fillStyle = oceanGrad;
  ctx.fillRect(0, 0, w, h);

  ctx.strokeStyle = 'rgba(130, 152, 168, 0.22)';
  ctx.lineWidth = 1.4;
  for (let lat = -75; lat <= 75; lat += 15) {
    const y = ((90 - lat) / 180) * h;
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
  }
  for (let lon = -180; lon <= 180; lon += 20) {
    const x = ((lon + 180) / 360) * w;
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
  }

  const drawContinent = (coords: [number, number][]) => {
    ctx.beginPath();
    coords.forEach(([lon, lat], i) => {
      const x = ((lon + 180) / 360) * w;
      const y = ((90 - lat) / 180) * h;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.closePath(); ctx.fill(); ctx.stroke();
  };

  ctx.fillStyle = 'rgba(176, 192, 204, 0.44)';
  ctx.strokeStyle = 'rgba(128, 150, 168, 0.28)';
  ctx.lineWidth = 1.8;

  drawContinent([[-168,66],[-152,70],[-128,70],[-100,72],[-78,63],[-64,58],[-55,48],[-70,42],[-76,35],[-81,26],[-88,29],[-96,26],[-97,20],[-87,15],[-80,9],[-85,10],[-94,16],[-105,20],[-112,27],[-118,34],[-125,42],[-131,52],[-141,60],[-162,57]]);
  drawContinent([[-52,60],[-42,65],[-20,74],[-25,81],[-55,82],[-66,75],[-56,66]]);
  drawContinent([[-79,10],[-69,11],[-59,6],[-48,0],[-36,-6],[-35,-13],[-40,-23],[-52,-33],[-64,-44],[-68,-54],[-74,-50],[-72,-35],[-71,-18],[-80,-4]]);
  drawContinent([[-9,37],[-9,43],[-2,48],[4,52],[9,55],[6,61],[15,68],[28,71],[42,67],[55,68],[60,56],[48,46],[40,44],[28,41],[22,37],[15,40],[10,44],[3,42],[-5,36]]);
  drawContinent([[-17,15],[-16,24],[-10,31],[-2,35],[10,37],[16,32],[32,31],[42,16],[51,11],[42,-2],[40,-14],[33,-26],[24,-34],[17,-33],[14,-20],[11,-6],[6,4],[-5,5],[-13,9]]);
  drawContinent([[27,41],[40,44],[55,52],[60,66],[85,73],[115,74],[145,71],[172,65],[162,56],[142,52],[134,42],[122,38],[121,30],[114,22],[108,16],[103,10],[100,14],[97,22],[91,22],[87,20],[80,12],[77,8],[73,16],[69,23],[61,25],[55,22],[46,13],[38,22],[33,30],[36,36]]);
  drawContinent([[79.7,9.6],[81.8,7.6],[80.8,6.0],[79.8,7.2]]);
  drawContinent([[130,31],[136,35],[141,41],[144,44],[139,36],[132,32]]);
  drawContinent([[98,4],[106,-6],[116,-8],[122,-7],[114,-4],[104,1]]);
  drawContinent([[114,-22],[125,-14],[136,-12],[143,-15],[150,-24],[153,-30],[149,-37],[140,-37],[130,-32],[115,-34],[113,-27]]);

  ctx.fillStyle = 'rgba(120, 142, 160, 0.08)';
  for (let i = 0; i < 1500; i++) ctx.fillRect((i * 7919) % w, (i * 6271) % h, 2, 2);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

function latLonToVec3(latDeg: number, lonDeg: number, r = GLOBE_RADIUS + 0.015): THREE.Vector3 {
  const phi = THREE.MathUtils.degToRad(90 - latDeg);
  const theta = THREE.MathUtils.degToRad(lonDeg + 180);
  return new THREE.Vector3(-r * Math.sin(phi) * Math.cos(theta), r * Math.cos(phi), r * Math.sin(phi) * Math.sin(theta));
}

function createGreatCircleArc(a: THREE.Vector3, b: THREE.Vector3, lift = 0.1, segments = 36): THREE.Vector3[] {
  const pts: THREE.Vector3[] = [];
  const angle = a.angleTo(b);
  for (let i = 0; i <= segments; i++) {
    const t = i / segments;
    const dir = new THREE.Vector3().copy(a).lerp(b, t).normalize();
    pts.push(dir.multiplyScalar(GLOBE_RADIUS + 0.02 + Math.sin(t * Math.PI) * lift * Math.max(0.45, angle)));
  }
  return pts;
}

interface HubNode { id: string; label?: string; lat: number; lon: number; labelOffset?: [number, number, number]; }

const HUB_NODES: HubNode[] = [
  { id: 'NDLS', label: 'NDLS', lat: 41, lon: -94, labelOffset: [0, 0.16, 0] },
  { id: 'CNB', label: 'CNB', lat: 24, lon: -70, labelOffset: [0.06, 0.14, 0] },
  { id: 'HWH', label: 'HWH', lat: 6, lon: -48, labelOffset: [0.09, 0.14, 0] },
  { id: 'BCT', label: 'BCT', lat: 14, lon: -124, labelOffset: [-0.09, 0.14, 0] },
  { id: 'PUNE', label: 'PUNE', lat: -17, lon: -110, labelOffset: [-0.02, -0.16, 0] },
  { id: 'MAS', lat: -24, lon: -66 }, { id: 'HYB', lat: -2, lon: -88 }, { id: 'ADI', lat: 29, lon: -116 },
  { id: 'R1', lat: 36, lon: -20 }, { id: 'R2', lat: 12, lon: 18 }, { id: 'R3', lat: -16, lon: 28 },
  { id: 'R4', lat: 32, lon: 75 }, { id: 'R5', lat: -8, lon: 92 }, { id: 'R6', lat: 18, lon: 145 },
  { id: 'R7', lat: -20, lon: 155 }, { id: 'R8', lat: 44, lon: -152 },
];

const NETWORK_EDGES: [string, string][] = [
  ['NDLS','CNB'],['NDLS','BCT'],['NDLS','ADI'],['NDLS','HWH'],['NDLS','R8'],['NDLS','R1'],
  ['CNB','HWH'],['CNB','HYB'],['CNB','BCT'],['CNB','PUNE'],
  ['HWH','MAS'],['HWH','HYB'],['HWH','R1'],['HWH','R2'],
  ['BCT','PUNE'],['BCT','ADI'],['BCT','HYB'],['BCT','R8'],
  ['PUNE','MAS'],['PUNE','HYB'],['HYB','MAS'],
  ['R1','R2'],['R2','R3'],['R2','R4'],['R3','R5'],['R4','R5'],
  ['R4','R6'],['R5','R7'],['R6','R7'],['R6','R8'],['R7','PUNE'],['R8','ADI'],['R3','MAS'],
];

function AtmosphereGlow() {
  const mat = useMemo(() => new THREE.ShaderMaterial({
    uniforms: { glowColor: { value: new THREE.Color('#c8dce9') } },
    vertexShader: `varying vec3 vNormal; varying vec3 vViewDir; void main(){ vec4 mv=modelViewMatrix*vec4(position,1.0); vNormal=normalize(normalMatrix*normal); vViewDir=normalize(-mv.xyz); gl_Position=projectionMatrix*mv; }`,
    fragmentShader: `uniform vec3 glowColor; varying vec3 vNormal; varying vec3 vViewDir; void main(){ float rim=1.0-max(dot(vNormal,vViewDir),0.0); gl_FragColor=vec4(glowColor, pow(rim,3.0)*0.65); }`,
    transparent: true, side: THREE.FrontSide, depthWrite: false,
  }), []);
  useEffect(() => () => mat.dispose(), [mat]);
  return <mesh material={mat}><sphereGeometry args={[GLOBE_RADIUS * 1.035, 64, 48]} /></mesh>;
}

function HubNodeMarker({ node, position, globeRef }: { node: HubNode; position: THREE.Vector3; globeRef: React.RefObject<THREE.Group | null>; }) {
  const labelRef = useRef<THREE.SpriteMaterial>(null);

  const labelTexture = useMemo(() => {
    if (!node.label) return null;

    const canvas = document.createElement('canvas');
    canvas.width = 384;
    canvas.height = 128;

    const ctx = canvas.getContext('2d')!;

    ctx.font = '700 56px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';

    ctx.strokeStyle = 'rgba(255,255,255,0.95)';
    ctx.lineWidth = 10;
    ctx.lineJoin = 'round';
    ctx.strokeText(node.label, 192, 64);

    ctx.fillStyle = '#16232d';
    ctx.fillText(node.label, 192, 64);

    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;

    return texture;
  }, [node.label]);

  useEffect(
    () => () => labelTexture?.dispose(),
    [labelTexture],
  );
  const worldPos = useMemo(() => new THREE.Vector3(), []);
  const globeCenter = useMemo(() => new THREE.Vector3(), []);
  const normal = useMemo(() => new THREE.Vector3(), []);
  const toCam = useMemo(() => new THREE.Vector3(), []);
  const { camera } = useThree();

  useFrame(() => {
    if (!labelRef.current || !globeRef.current) return;
    globeRef.current.getWorldPosition(globeCenter);
    worldPos.copy(position).applyMatrix4(globeRef.current.matrixWorld);
    normal.copy(worldPos).sub(globeCenter).normalize();
    toCam.copy(camera.position).sub(worldPos).normalize();
    labelRef.current.opacity = THREE.MathUtils.smoothstep(normal.dot(toCam), 0.1, 0.42);
  });

  const isPrimary = Boolean(node.label);
  return (
    <group position={position}>
      <mesh>
        <sphereGeometry args={[isPrimary ? 0.056 : 0.032, 16, 16]} />
        <meshStandardMaterial color={isPrimary ? '#2c5ea6' : '#6c8eb5'} emissive={isPrimary ? '#3f76c7' : '#5579a0'} emissiveIntensity={isPrimary ? 0.65 : 0.35} roughness={0.25} />
      </mesh>
      <mesh>
        <sphereGeometry args={[isPrimary ? 0.12 : 0.068, 16, 16]} />
        <meshBasicMaterial color={isPrimary ? '#6091d8' : '#8eaad0'} transparent opacity={isPrimary ? 0.26 : 0.16} depthWrite={false} />
      </mesh>
      {labelTexture && (
        <sprite
          position={node.labelOffset ?? [0, 0.14, 0]}
          scale={[0.48, 0.16, 1]}
          renderOrder={10}
        >
          <spriteMaterial
            ref={labelRef}
            map={labelTexture}
            transparent
            depthWrite={false}
            toneMapped={false}
          />
        </sprite>
      )}
    </group>
  );
}

function NetworkGlobe({ animate }: { animate: boolean }) {
  const globeRef = useRef<THREE.Group>(null);
  const texture = useMemo(() => createGlobeTexture(), []);
  useEffect(() => () => texture.dispose(), [texture]);

  const nodeMap = useMemo(() => {
    const map = new Map<string, { node: HubNode; pos: THREE.Vector3 }>();
    for (const node of HUB_NODES) map.set(node.id, { node, pos: latLonToVec3(node.lat, node.lon) });
    return map;
  }, []);

  const arcLines = useMemo(() => NETWORK_EDGES.map(([aId, bId]) => {
    const a = nodeMap.get(aId)!; const b = nodeMap.get(bId)!;
    const isMajor = Boolean(a.node.label && b.node.label);
    return { key: `${aId}-${bId}`, points: createGreatCircleArc(a.pos, b.pos, isMajor ? 0.085 : 0.055, 36), isMajor };
  }), [nodeMap]);

  useFrame((_, delta) => { if (animate && globeRef.current) globeRef.current.rotation.y += delta * 0.085; });

  return (
    <group position={[-0.1, 0.12, 0]}>
      <group ref={globeRef} rotation={[0.12, 0.02, -0.04]}>
        <mesh><sphereGeometry args={[GLOBE_RADIUS * 0.96, 48, 36]} /><meshBasicMaterial color="#e4ebee" transparent opacity={0.44} depthWrite={false} /></mesh>
        <mesh>
          <sphereGeometry args={[GLOBE_RADIUS, 72, 54]} />
          <meshPhysicalMaterial map={texture} color="#f7f9fa" transparent opacity={0.86} roughness={0.28} metalness={0.04} clearcoat={0.35} clearcoatRoughness={0.28} />
        </mesh>
        <mesh><sphereGeometry args={[GLOBE_RADIUS * 1.006, 26, 16]} /><meshBasicMaterial color="#8ba1b3" wireframe transparent opacity={0.07} depthWrite={false} /></mesh>
        {arcLines.map(({ key, points, isMajor }) => (
          <Line key={key} points={points} color={isMajor ? '#6d8aa6' : '#96aab9'} lineWidth={isMajor ? 1.3 : 0.8} transparent opacity={isMajor ? 0.65 : 0.34} />
        ))}
        {Array.from(nodeMap.values()).map(({ node, pos }) => (
          <HubNodeMarker key={node.id} node={node} position={pos} globeRef={globeRef} />
        ))}
      </group>
      <AtmosphereGlow />
    </group>
  );
}
const ORBIT_TILT = new THREE.Euler(0.18, -0.06, 0.24, 'XYZ');
const TRACK_RADIUS_X = 2.52;
const TRACK_RADIUS_Z = 2.1;
const RAIL_HALF_GAUGE = 0.125;
const RAIL_HEIGHT = 0.042;
const SLEEPER_COUNT = 116;

function buildOrbitCurve(): THREE.CatmullRomCurve3 {
  const pts: THREE.Vector3[] = [];
  const count = 96;
  for (let i = 0; i < count; i++) {
    const t = (i / count) * Math.PI * 2;
    pts.push(new THREE.Vector3(Math.cos(t) * TRACK_RADIUS_X, Math.sin(t) * -0.1, Math.sin(t) * TRACK_RADIUS_Z));
  }
  return new THREE.CatmullRomCurve3(pts, true, 'centripetal');
}

function RailwayTrack({ curve }: { curve: THREE.CatmullRomCurve3 }) {
  const sleepersRef = useRef<THREE.InstancedMesh>(null);
  const { leftRailGeo, rightRailGeo, ballastGeo } = useMemo(() => {
    const up = new THREE.Vector3(0, 1, 0);
    const leftPts: THREE.Vector3[] = [];
    const rightPts: THREE.Vector3[] = [];
    const centerPts: THREE.Vector3[] = [];
    const segs = 160;
    for (let i = 0; i < segs; i++) {
      const u = i / segs;
      const p = curve.getPointAt(u);
      const tangent = curve.getTangentAt(u).normalize();
      const side = new THREE.Vector3().crossVectors(tangent, up).normalize();
      leftPts.push(p.clone().addScaledVector(side, -RAIL_HALF_GAUGE).addScaledVector(up, RAIL_HEIGHT * 0.55));
      rightPts.push(p.clone().addScaledVector(side, RAIL_HALF_GAUGE).addScaledVector(up, RAIL_HEIGHT * 0.55));
      centerPts.push(p.clone().addScaledVector(up, -0.012));
    }
    return {
      leftRailGeo: new THREE.TubeGeometry(new THREE.CatmullRomCurve3(leftPts, true, 'centripetal'), 180, 0.017, 8, true),
      rightRailGeo: new THREE.TubeGeometry(new THREE.CatmullRomCurve3(rightPts, true, 'centripetal'), 180, 0.017, 8, true),
      ballastGeo: new THREE.TubeGeometry(new THREE.CatmullRomCurve3(centerPts, true, 'centripetal'), 140, 0.1, 6, true),
    };
  }, [curve]);

  useEffect(() => () => { leftRailGeo.dispose(); rightRailGeo.dispose(); ballastGeo.dispose(); }, [leftRailGeo, rightRailGeo, ballastGeo]);

  useEffect(() => {
    if (!sleepersRef.current) return;
    const dummy = new THREE.Object3D();
    const up = new THREE.Vector3(0, 1, 0);
    const rotMat = new THREE.Matrix4();
    for (let i = 0; i < SLEEPER_COUNT; i++) {
      const u = i / SLEEPER_COUNT;
      const pos = curve.getPointAt(u);
      const tangent = curve.getTangentAt(u).normalize();
      const side = new THREE.Vector3().crossVectors(tangent, up).normalize();
      const trueUp = new THREE.Vector3().crossVectors(side, tangent).normalize();
      rotMat.makeBasis(tangent, trueUp, side);
      dummy.position.copy(pos);
      dummy.quaternion.setFromRotationMatrix(rotMat);
      dummy.updateMatrix();
      sleepersRef.current.setMatrixAt(i, dummy.matrix);
    }
    sleepersRef.current.instanceMatrix.needsUpdate = true;
  }, [curve]);

  return (
    <group>
      <mesh geometry={ballastGeo} scale={[1, 0.14, 1]}>
        <meshStandardMaterial color="#8f9596" transparent opacity={0.14} roughness={1} depthWrite={false} />
      </mesh>
      <instancedMesh ref={sleepersRef} args={[undefined, undefined, SLEEPER_COUNT]}>
        <boxGeometry args={[0.058, 0.022, 0.44]} />
        <meshStandardMaterial color="#757873" roughness={0.82} metalness={0.05} />
      </instancedMesh>
      <mesh geometry={leftRailGeo}><meshStandardMaterial color="#7d8994" metalness={0.84} roughness={0.22} /></mesh>
      <mesh geometry={rightRailGeo}><meshStandardMaterial color="#7d8994" metalness={0.84} roughness={0.22} /></mesh>
    </group>
  );
}

function createCarBodyGeometry(length: number, width: number, height: number, bevel = 0.032): THREE.ExtrudeGeometry {
  const hw = width / 2 - bevel;
  const hh = height / 2 - bevel;
  const r = 0.055;
  const shape = new THREE.Shape();
  shape.moveTo(-hw + r, -hh);
  shape.lineTo(hw - r, -hh);
  shape.quadraticCurveTo(hw, -hh, hw, -hh + r * 0.55);
  shape.lineTo(hw, hh - r);
  shape.quadraticCurveTo(hw, hh, hw - r, hh);
  shape.lineTo(-hw + r, hh);
  shape.quadraticCurveTo(-hw, hh, -hw, hh - r);
  shape.lineTo(-hw, -hh + r * 0.55);
  shape.quadraticCurveTo(-hw, -hh, -hw + r, -hh);
  const geo = new THREE.ExtrudeGeometry(shape, { depth: length - bevel * 2, bevelEnabled: true, bevelSegments: 4, steps: 1, bevelSize: bevel, bevelThickness: bevel });
  geo.center();
  geo.rotateY(Math.PI / 2);
  return geo;
}

function createAeroNoseGeometry(): THREE.ExtrudeGeometry {
  const profile = new THREE.Shape();
  profile.moveTo(0, -0.15);
  profile.lineTo(0.24, -0.15);
  profile.quadraticCurveTo(0.46, -0.14, 0.56, -0.055);
  profile.quadraticCurveTo(0.58, -0.01, 0.52, 0.025);
  profile.quadraticCurveTo(0.32, 0.135, 0.12, 0.16);
  profile.lineTo(0, 0.16);
  profile.closePath();
  const geo = new THREE.ExtrudeGeometry(profile, { depth: 0.285, bevelEnabled: true, bevelSegments: 5, bevelSize: 0.036, bevelThickness: 0.038 });
  geo.translate(0, 0, -0.1425);
  return geo;
}

function BogieSet({ xOffset }: { xOffset: number }) {
  return (
    <group position={[xOffset, 0.088, 0]}>
      <mesh><boxGeometry args={[0.26, 0.055, 0.28]} /><meshStandardMaterial color="#27313d" roughness={0.62} metalness={0.45} /></mesh>
      {[-0.088, 0.088].map((wx) => [-RAIL_HALF_GAUGE, RAIL_HALF_GAUGE].map((wz) => (
        <mesh key={`${wx}-${wz}`} position={[wx, -0.002, wz]} rotation={[Math.PI / 2, 0, 0]}>
          <cylinderGeometry args={[0.046, 0.046, 0.028, 16]} />
          <meshStandardMaterial color="#3c4652" metalness={0.75} roughness={0.3} />
        </mesh>
      )))}
    </group>
  );
}

function PassengerWindows({ length, windowCount = 4 }: { length: number; windowCount?: number }) {
  const usable = length - 0.2;
  const step = usable / windowCount;
  const winW = step * 0.72;
  return (
    <>
      {Array.from({ length: windowCount }, (_, i) => {
        const x = -usable / 2 + step * (i + 0.5);
        return (
          <group key={i}>
            {[-1, 1].map((side) => (
              <mesh key={side} position={[x, 0.325, side * 0.187]}>
                <boxGeometry args={[winW, 0.102, 0.006]} />
                <meshPhysicalMaterial color="#132236" roughness={0.08} metalness={0.55} clearcoat={1} clearcoatRoughness={0.08} />
              </mesh>
            ))}
          </group>
        );
      })}
    </>
  );
}

function CoachCar({ length = 0.88, hasPantograph = false, bodyGeo }: { length?: number; hasPantograph?: boolean; bodyGeo: THREE.ExtrudeGeometry; }) {
  return (
    <group>
      <mesh geometry={bodyGeo} position={[0, 0.31, 0]}>
        <meshPhysicalMaterial color="#f1f4f7" roughness={0.22} metalness={0.14} clearcoat={0.5} clearcoatRoughness={0.2} />
      </mesh>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[0, 0.325, side * 0.182]}><boxGeometry args={[length - 0.03, 0.132, 0.008]} /><meshStandardMaterial color="#233754" roughness={0.32} metalness={0.25} /></mesh>
          <mesh position={[0, 0.195, side * 0.182]}><boxGeometry args={[length - 0.02, 0.044, 0.008]} /><meshStandardMaterial color="#29436b" roughness={0.28} metalness={0.28} /></mesh>
          <mesh position={[0, 0.422, side * 0.176]}><boxGeometry args={[length - 0.06, 0.014, 0.008]} /><meshStandardMaterial color="#45658e" roughness={0.35} /></mesh>
          {[-length * 0.39, length * 0.39].map((dx) => (
            <mesh key={dx} position={[dx, 0.275, side * 0.184]}><boxGeometry args={[0.095, 0.22, 0.006]} /><meshStandardMaterial color="#d8e0e8" roughness={0.32} metalness={0.2} /></mesh>
          ))}
        </group>
      ))}
      <PassengerWindows length={length - 0.16} windowCount={4} />
      <mesh position={[0, 0.13, 0]}><boxGeometry args={[length - 0.08, 0.055, 0.32]} /><meshStandardMaterial color="#2c3745" roughness={0.55} metalness={0.35} /></mesh>
      <mesh position={[-length * 0.18, 0.482, 0]}><boxGeometry args={[0.26, 0.036, 0.18]} /><meshStandardMaterial color="#ced6de" roughness={0.45} metalness={0.25} /></mesh>
      <mesh position={[length * 0.2, 0.482, 0]}><boxGeometry args={[0.2, 0.032, 0.18]} /><meshStandardMaterial color="#ced6de" roughness={0.45} metalness={0.25} /></mesh>
      {hasPantograph && (
        <group position={[0, 0.49, 0]}>
          <mesh position={[0, 0.015, 0]}><boxGeometry args={[0.16, 0.02, 0.12]} /><meshStandardMaterial color="#3c4856" metalness={0.65} roughness={0.3} /></mesh>
          <mesh position={[0.04, 0.055, 0]} rotation={[0, 0, -0.58]}><boxGeometry args={[0.16, 0.014, 0.025]} /><meshStandardMaterial color="#4e5d6e" metalness={0.75} roughness={0.28} /></mesh>
          <mesh position={[-0.03, 0.095, 0]} rotation={[0, 0, 0.46]}><boxGeometry args={[0.15, 0.012, 0.022]} /><meshStandardMaterial color="#4e5d6e" metalness={0.75} roughness={0.28} /></mesh>
          <mesh position={[-0.09, 0.122, 0]}><boxGeometry args={[0.024, 0.012, 0.19]} /><meshStandardMaterial color="#2a3440" metalness={0.8} roughness={0.22} /></mesh>
        </group>
      )}
      <BogieSet xOffset={-length * 0.3} />
      <BogieSet xOffset={length * 0.3} />
    </group>
  );
}

function LeadLocomotiveCar({ bodyGeo, noseGeo, isRear = false }: { bodyGeo: THREE.ExtrudeGeometry; noseGeo: THREE.ExtrudeGeometry; isRear?: boolean; }) {
  const length = 0.78;
  return (
    <group rotation={[0, isRear ? Math.PI : 0, 0]}>
      <mesh geometry={bodyGeo} position={[-0.08, 0.31, 0]}>
        <meshPhysicalMaterial color="#f1f4f7" roughness={0.22} metalness={0.14} clearcoat={0.5} clearcoatRoughness={0.2} />
      </mesh>
      <mesh geometry={noseGeo} position={[0.26, 0.305, 0]}>
        <meshPhysicalMaterial color="#edf1f5" roughness={0.2} metalness={0.16} clearcoat={0.6} clearcoatRoughness={0.16} />
      </mesh>
      <mesh position={[0.63, 0.275, 0]} rotation={[0, 0, -0.34]}>
        <boxGeometry args={[0.28, 0.095, 0.32]} />
        <meshStandardMaterial color="#1f314c" roughness={0.26} metalness={0.35} />
      </mesh>
      <mesh position={[0.545, 0.41, 0]} rotation={[0, 0, -0.46]}>
        <boxGeometry args={[0.28, 0.088, 0.305]} />
        <meshPhysicalMaterial color="#0f1d30" roughness={0.05} metalness={0.75} clearcoat={1} clearcoatRoughness={0.05} />
      </mesh>
      {[-0.095, 0.095].map((hz) => (
        <mesh key={hz} position={[0.805, 0.248, hz]} rotation={[0, 0, -0.18]}>
          <boxGeometry args={[0.052, 0.032, 0.072]} />
          <meshStandardMaterial color={isRear ? '#d94848' : '#fffdf4'} emissive={isRear ? '#d94848' : '#fff6da'} emissiveIntensity={isRear ? 1.1 : 1.7} />
        </mesh>
      ))}
      <mesh position={[0.64, 0.175, 0]} rotation={[0, 0, 0.22]}>
        <boxGeometry args={[0.25, 0.075, 0.31]} />
        <meshStandardMaterial color="#273a55" roughness={0.4} metalness={0.3} />
      </mesh>
      {[-1, 1].map((side) => (
        <group key={side}>
          <mesh position={[-0.09, 0.325, side * 0.182]}><boxGeometry args={[length - 0.05, 0.132, 0.008]} /><meshStandardMaterial color="#233754" roughness={0.32} metalness={0.25} /></mesh>
          <mesh position={[0.38, 0.23, side * 0.183]} rotation={[0, 0, -0.18]}><boxGeometry args={[0.32, 0.048, 0.008]} /><meshStandardMaterial color="#2f5285" roughness={0.28} metalness={0.32} /></mesh>
          <mesh position={[-0.08, 0.195, side * 0.182]}><boxGeometry args={[length - 0.04, 0.044, 0.008]} /><meshStandardMaterial color="#29436b" roughness={0.28} metalness={0.28} /></mesh>
          <mesh position={[0.22, 0.328, side * 0.187]}><boxGeometry args={[0.16, 0.098, 0.006]} /><meshPhysicalMaterial color="#101f33" roughness={0.07} metalness={0.62} clearcoat={1} /></mesh>
        </group>
      ))}
      <group position={[-0.2, 0, 0]}><PassengerWindows length={0.46} windowCount={2} /></group>
      <mesh position={[-0.02, 0.13, 0]}><boxGeometry args={[0.78, 0.055, 0.32]} /><meshStandardMaterial color="#2c3745" roughness={0.55} metalness={0.35} /></mesh>
      <mesh position={[-0.14, 0.482, 0]}><boxGeometry args={[0.32, 0.032, 0.18]} /><meshStandardMaterial color="#ced6de" roughness={0.45} metalness={0.25} /></mesh>
      <BogieSet xOffset={-0.31} />
      <BogieSet xOffset={0.24} />
    </group>
  );
}

function ArticulatedTrain({ curve, animate }: { curve: THREE.CatmullRomCurve3; animate: boolean }) {
  const carRefs = useRef<(THREE.Group | null)[]>([null, null, null, null]);
  const gangwayRefs = useRef<(THREE.Group | null)[]>([null, null, null]);
  const { coachBodyGeo, leadBodyGeo, noseGeo } = useMemo(() => ({
    coachBodyGeo: createCarBodyGeometry(0.88, 0.36, 0.34, 0.032),
    leadBodyGeo: createCarBodyGeometry(0.76, 0.36, 0.34, 0.032),
    noseGeo: createAeroNoseGeometry(),
  }), []);

  useEffect(() => () => { coachBodyGeo.dispose(); leadBodyGeo.dispose(); noseGeo.dispose(); }, [coachBodyGeo, leadBodyGeo, noseGeo]);

  const totalLen = useMemo(() => curve.getLength(), [curve]);
  const carOffsets = useMemo(() => [0, -0.98 / totalLen, -1.94 / totalLen, -2.92 / totalLen], [totalLen]);
  const gangwayOffsets = useMemo(() => [-0.50 / totalLen, -1.46 / totalLen, -2.42 / totalLen], [totalLen]);
  const up = useMemo(() => new THREE.Vector3(0, 1, 0), []);
  const tangent = useMemo(() => new THREE.Vector3(), []);
  const side = useMemo(() => new THREE.Vector3(), []);
  const trueUp = useMemo(() => new THREE.Vector3(), []);
  const rotMat = useMemo(() => new THREE.Matrix4(), []);

  const placeOnCurve = (obj: THREE.Group, uRaw: number) => {
    const u = ((uRaw % 1) + 1) % 1;
    const pos = curve.getPointAt(u);
    curve.getTangentAt(u, tangent).normalize();
    side.crossVectors(tangent, up).normalize();
    trueUp.crossVectors(side, tangent).normalize();
    rotMat.makeBasis(tangent, trueUp, side);
    obj.position.copy(pos);
    obj.quaternion.setFromRotationMatrix(rotMat);
  };

  const HEAD_START = 0.19;

  useEffect(() => {
    carRefs.current.forEach((car, i) => { if (car) placeOnCurve(car, HEAD_START + carOffsets[i]); });
    gangwayRefs.current.forEach((gw, i) => { if (gw) placeOnCurve(gw, HEAD_START + gangwayOffsets[i]); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useFrame(({ clock }) => {
    const headU = HEAD_START + (animate ? clock.getElapsedTime() * 0.022 : 0);
    carRefs.current.forEach((car, i) => { if (car) placeOnCurve(car, headU + carOffsets[i]); });
    gangwayRefs.current.forEach((gw, i) => { if (gw) placeOnCurve(gw, headU + gangwayOffsets[i]); });
  });

  return (
    <group>
      <group ref={(el) => { carRefs.current[0] = el; }}><LeadLocomotiveCar bodyGeo={leadBodyGeo} noseGeo={noseGeo} /></group>
      <group ref={(el) => { carRefs.current[1] = el; }}><CoachCar bodyGeo={coachBodyGeo} /></group>
      <group ref={(el) => { carRefs.current[2] = el; }}><CoachCar bodyGeo={coachBodyGeo} hasPantograph /></group>
      <group ref={(el) => { carRefs.current[3] = el; }}><LeadLocomotiveCar bodyGeo={leadBodyGeo} noseGeo={noseGeo} isRear /></group>
      {[0, 1, 2].map((i) => (
        <group key={i} ref={(el) => { gangwayRefs.current[i] = el; }}>
          <mesh position={[0, 0.305, 0]}><boxGeometry args={[0.16, 0.28, 0.28]} /><meshStandardMaterial color="#2a333f" roughness={0.78} metalness={0.2} /></mesh>
        </group>
      ))}
    </group>
  );
}

function HeroScene({ animate }: { animate: boolean }) {
  const orbitCurve = useMemo(() => buildOrbitCurve(), []);
  return (
    <>
      <hemisphereLight args={['#ffffff', '#d8dee0', 1.5]} />
      <directionalLight position={[5.5, 6.5, 6]} intensity={1.9} color="#fffdf8" />
      <directionalLight position={[-5.5, 2.5, -3.5]} intensity={1.0} color="#c2d8ea" />
      <directionalLight position={[0, -4, 4]} intensity={0.48} color="#edf1ef" />
      <Environment resolution={256} frames={1} environmentIntensity={0.62}>
        <Lightformer form="rect" intensity={2.2} position={[0, 6, 4]} scale={[14, 5, 1]} color="#ffffff" />
        <Lightformer form="rect" intensity={1.4} position={[-6, 2, 2]} scale={[8, 6, 1]} color="#d8e6f2" />
        <Lightformer form="rect" intensity={1.1} position={[6, 3, -2]} scale={[8, 6, 1]} color="#fff8eb" />
        <Lightformer form="ring" intensity={0.7} position={[0, -5, 0]} scale={[12, 12, 1]} rotation={[-Math.PI / 2, 0, 0]} color="#e6e9e4" />
      </Environment>
      <NetworkGlobe animate={animate} />
      <group rotation={ORBIT_TILT} position={[0.02, -0.24, 0]}>
        <RailwayTrack curve={orbitCurve} />
        <ArticulatedTrain curve={orbitCurve} animate={animate} />
      </group>
      <OrbitControls enablePan={false} enableZoom={false} enableRotate minPolarAngle={Math.PI * 0.34} maxPolarAngle={Math.PI * 0.56} rotateSpeed={0.45} enableDamping dampingFactor={0.07} />
    </>
  );
}

export function GlobeTrainScene({ reduceMotion = false }: { reduceMotion?: boolean }) {
  const fallback = <div className="globe-scene__fallback"><span className="fallback-globe" /></div>;
  return (
    <div className="globe-scene" role="img" aria-label="Rotating translucent globe with Indian railway hubs NDLS, CNB, HWH, BCT, and PUNE, circled by a modern passenger train on curved tracks">
      <div className="globe-scene__halo" />
      <div className="globe-scene__shadow" />
      <CanvasErrorBoundary fallback={fallback}>
        <Suspense fallback={fallback}>
          <Canvas camera={{ position: [0.06, 1.32, 7.65], fov: 32 }} dpr={[1, 2]} gl={{ antialias: true, alpha: true, toneMapping: THREE.ACESFilmicToneMapping, toneMappingExposure: 1.05 }}>
            <HeroScene animate={!reduceMotion} />
          </Canvas>
        </Suspense>
      </CanvasErrorBoundary>
    </div>
  );
}