import { useMemo } from 'react';
import { useGLTF } from '@react-three/drei';
import * as THREE from 'three';

function ClonedGltf({
  url,
  position,
  rotationY = 0,
  scale = 1,
}: {
  url: string;
  position: [number, number, number];
  rotationY?: number;
  scale?: number;
}) {
  const { scene } = useGLTF(url);
  const clone = useMemo(() => {
    const c = scene.clone(true);
    c.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
      }
    });
    return c;
  }, [scene]);
  return <primitive object={clone} position={position} rotation={[0, rotationY, 0]} scale={scale} />;
}

export function PlatformBench({ position, rotationY = 0 }: { position: [number, number, number]; rotationY?: number }) {
  return <ClonedGltf url="/models/painted_wooden_bench/painted_wooden_bench_1k.gltf" position={position} rotationY={rotationY} scale={1.15} />;
}

export function PlatformTrashCan({ position }: { position: [number, number, number] }) {
  return <ClonedGltf url="/models/metal_trash_can/metal_trash_can_1k.gltf" position={position} scale={1.15} />;
}

export function ModularSeating({ position, rotationY = 0 }: { position: [number, number, number]; rotationY?: number }) {
  return <ClonedGltf url="/models/modular_street_seating/modular_street_seating_1k.gltf" position={position} rotationY={rotationY} scale={1.05} />;
}

export function RoadBarrier({ position, rotationY = 0 }: { position: [number, number, number]; rotationY?: number }) {
  return <ClonedGltf url="/models/concrete_road_barrier/concrete_road_barrier_1k.gltf" position={position} rotationY={rotationY} scale={1.1} />;
}

useGLTF.preload('/models/painted_wooden_bench/painted_wooden_bench_1k.gltf');
useGLTF.preload('/models/metal_trash_can/metal_trash_can_1k.gltf');
useGLTF.preload('/models/modular_street_seating/modular_street_seating_1k.gltf');
useGLTF.preload('/models/concrete_road_barrier/concrete_road_barrier_1k.gltf');