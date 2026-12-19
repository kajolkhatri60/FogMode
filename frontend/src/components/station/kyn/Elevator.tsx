export function Elevator({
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
  const h = bridgeY - deckY + 2.8;
  const op = dimmed ? 0.22 : 1;

  return (
    <group position={[xOffset, deckY, zLocal]}>
      {/* Glazed steel lift shaft */}
      <mesh position={[0, h / 2, 0]} castShadow>
        <boxGeometry args={[2.8, h, 2.8]} />
        <meshStandardMaterial
          color={highlight ? '#60a5fa' : '#9cc3de'}
          transparent
          opacity={dimmed ? 0.14 : highlight ? 0.58 : 0.38}
          roughness={0.14}
          metalness={0.45}
        />
      </mesh>
      {/* Corner structural steel mullions */}
      {[-1.4, 1.4].map((mx) =>
        [-1.4, 1.4].map((mz) => (
          <mesh key={`${mx}-${mz}`} position={[mx, h / 2, mz]}>
            <boxGeometry args={[0.24, h, 0.24]} />
            <meshStandardMaterial color="#46525e" metalness={0.78} roughness={0.34} transparent={dimmed} opacity={op} />
          </mesh>
        )),
      )}
      {/* Machine room cap & roof overhang */}
      <mesh position={[0, h + 0.5, 0]} castShadow>
        <boxGeometry args={[3.4, 1.0, 3.4]} />
        <meshStandardMaterial color={highlight ? '#1d4ed8' : '#3c5a7a'} roughness={0.55} metalness={0.4} transparent={dimmed} opacity={op} />
      </mesh>
    </group>
  );
}