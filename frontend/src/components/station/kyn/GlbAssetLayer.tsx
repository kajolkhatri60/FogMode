import { Component, ReactNode, Suspense, useEffect, useState } from 'react';
import { useGLTF } from '@react-three/drei';

class GlbErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? null : this.props.children; }
}

function LoadedGlb({ url, position, scale, rotationY = 0 }: { url: string; position: [number, number, number]; scale: number; rotationY?: number }) {
  const { scene } = useGLTF(url);
  return <primitive object={scene} position={position} scale={scale} rotation={[0, rotationY, 0]} castShadow receiveShadow />;
}

/**
 * Optional drop-in GLB/GLTF architectural model loader.
 * Drop a realistic .glb file into frontend/public/models/ (e.g. station.glb or train.glb)
 * and it mounts directly onto the station coordinates with zero code changes.
 */
export function GlbAssetLayer({ url, position = [0, 0, 0], scale = 1, rotationY = 0 }: { url: string; position?: [number, number, number]; scale?: number; rotationY?: number }) {
  const [exists, setExists] = useState(false);

  useEffect(() => {
    let active = true;
    fetch(url, { method: 'HEAD' })
      .then((res) => {
        const ct = res.headers.get('content-type') || '';
        if (active && res.ok && !ct.includes('text/html')) setExists(true);
      })
      .catch(() => {});
    return () => { active = false; };
  }, [url]);

  if (!exists) return null;
  return (
    <GlbErrorBoundary>
      <Suspense fallback={null}>
        <LoadedGlb url={url} position={position} scale={scale} rotationY={rotationY} />
      </Suspense>
    </GlbErrorBoundary>
  );
}