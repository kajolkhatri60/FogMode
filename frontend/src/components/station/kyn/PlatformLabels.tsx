import { Html } from '@react-three/drei';
import { Footprints, TrainFront, User } from 'lucide-react';
import { BRIDGE_DECK_Y_M, FOB_SPECS, PF_SPECS, stationX } from './constants';

export function PlatformLabels({
  startPos, endPos, startLabel, endLabel, inboundKey, outboundKey, activeFobId,
}: {
  startPos: [number, number, number]; endPos: [number, number, number];
  startLabel: string; endLabel: string; inboundKey: string; outboundKey: string; activeFobId: string;
}) {
  return (
    <group>
      {PF_SPECS.map((pf) => {
        const isIn = pf.id === inboundKey;
        const isOut = pf.id === outboundKey;
        return (
          <Html key={pf.id} position={[stationX(Math.min(460, pf.startM + pf.lengthM * 0.78)), 4.9, pf.z]} center zIndexRange={[2, 0]}>
            <div style={{
              padding: '2px 7px', borderRadius: 5, fontSize: 9.5, fontWeight: 800, whiteSpace: 'nowrap',
              background: 'rgba(255,255,255,0.94)',
              color: isIn ? '#1d4ed8' : isOut ? '#0f5132' : '#26323f',
              border: `1px solid ${isIn ? '#9bb8f7' : isOut ? '#8ec7aa' : '#cfd6de'}`,
              boxShadow: '0 2px 8px rgba(0,0,0,0.16)',
            }}>{pf.label}</div>
          </Html>
        );
      })}
      {FOB_SPECS.map((fob) => {
        const isAct = fob.id === activeFobId;
        if (fob.id === 'east' && !isAct) return null;
        return (
          <Html key={fob.id} position={[stationX(fob.meters), BRIDGE_DECK_Y_M + 7.4, fob.id === 'central' ? -12 : 20]} center zIndexRange={[3, 0]}>
            <div style={{
              display: 'inline-flex', alignItems: 'center', gap: 4,
              padding: isAct ? '3px 8px' : '2px 6px', borderRadius: 6,
              fontSize: isAct ? 9.5 : 8.5, fontWeight: 700, whiteSpace: 'nowrap',
              background: isAct ? 'rgba(255,255,255,0.97)' : 'rgba(255,255,255,0.85)',
              color: isAct ? '#1d4ed8' : '#475569',
              border: `1px solid ${isAct ? '#9bb8f7' : '#d5dce4'}`,
              boxShadow: '0 3px 10px rgba(0,0,0,0.16)',
            }}>
              <Footprints size={isAct ? 10 : 9} color={isAct ? '#2458f0' : '#64748b'} />{fob.label}
            </div>
          </Html>
        );
      })}
      <Html position={[startPos[0], startPos[1] + 9.2, startPos[2]]} center zIndexRange={[5, 0]}>
        <div style={{
          display: 'inline-flex', alignItems: 'center', gap: 5, padding: '4px 9px', borderRadius: 9,
          background: 'rgba(255,255,255,0.97)', border: '1px solid #c6d6fa',
          boxShadow: '0 5px 16px rgba(0,0,0,0.2)', fontSize: 10, fontWeight: 700, color: '#142238', whiteSpace: 'nowrap',
        }}>
          <span style={{ width: 17, height: 17, borderRadius: '50%', background: '#2458f0', color: '#fff', display: 'grid', placeItems: 'center' }}><User size={10} /></span>
          {startLabel}
        </div>
      </Html>
      <Html position={[endPos[0], endPos[1] + 9.2, endPos[2]]} center zIndexRange={[5, 0]}>
        <div style={{
          display: 'inline-flex', alignItems: 'center', gap: 5, padding: '4px 9px', borderRadius: 9,
          background: 'rgba(255,255,255,0.97)', border: '1px solid #b5decb',
          boxShadow: '0 5px 16px rgba(0,0,0,0.2)', fontSize: 10, fontWeight: 700, color: '#0c3a2b', whiteSpace: 'nowrap',
        }}>
          <TrainFront size={11} color="#146b53" />{endLabel}
        </div>
      </Html>
    </group>
  );
}