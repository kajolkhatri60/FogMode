export function Staircase({
  xOffset,
  zLocal,
  deckY,
  bridgeY,
  highlight,
  dimmed,
}: {
  xOffset: number;
  zLocal: number;
  deckY: number;
  bridgeY: number;
  highlight: boolean;
  dimmed: boolean;
}) {
  const steps = 14;
  const rise = bridgeY - deckY;
  const run = 10.5;
  const width = 2.6;
  const op = dimmed ? 0.28 : 1;

  return (
    <group position={[xOffset, deckY, zLocal]}>
      {Array.from({ length: steps }, (_, i) => {
        const f = (i + 0.5) / steps;
        return (
          <mesh key={i} position={[(1 - f) * run, f * rise, 0]} castShadow receiveShadow>
            <boxGeometry args={[run / steps + 0.2, rise / steps + 0.14, width]} />
            <meshStandardMaterial
              color={highlight ? '#d8e4fb' : '#9aa0a6'}
              roughness={0.86}
              transparent={dimmed}
              opacity={op}
            />
          </mesh>
        );
      })}
      {/* Structural steel stringer beams & stainless tubular handrails */}
      {[-width / 2, width / 2].map((sz) => {
        const len = Math.hypot(run, rise);
        const ang = Math.atan2(rise, run);
        return (
          <group key={sz}>
            <mesh position={[run * 0.5, rise * 0.5 - 0.15, sz]} rotation={[0, 0, -ang]}>
              <boxGeometry args={[len, 0.35, 0.18]} />
              <meshStandardMaterial color="#586470" metalness={0.68} roughness={0.4} transparent={dimmed} opacity={op} />
            </mesh>
            <mesh position={[run * 0.5, rise * 0.5 + 1.0, sz]} rotation={[0, 0, -ang]}>
              <boxGeometry args={[len, 0.1, 0.1]} />
              <meshStandardMaterial color={highlight ? '#2563eb' : '#b8c4d0'} metalness={0.85} roughness={0.22} transparent={dimmed} opacity={op} />
            </mesh>
          </group>
        );
      })}
    </group>
  );
}