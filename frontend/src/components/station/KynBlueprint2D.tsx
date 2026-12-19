import { KYN_COACHES, KYN_PLATFORMS, classifyRisk, formatDuration } from '../../data/fogmodeData';
import { useJourney } from '../../context/JourneyContext';

export function KynBlueprint2D() {
  const { inboundPlatform, outboundPlatform, inboundCoach, outboundCoach, transfer, bufferSec } = useJourney();
  const risk = classifyRisk(bufferSec);
  const fromKey = inboundPlatform === '1' || inboundPlatform === '1A' ? '1A' : inboundPlatform === '3' || inboundPlatform === '2' ? '2' : inboundPlatform === '5' || inboundPlatform === '4' ? '4' : '7';
  const toKey = outboundPlatform === '1' || outboundPlatform === '1A' ? '1A' : outboundPlatform === '3' || outboundPlatform === '2' ? '2' : outboundPlatform === '5' || outboundPlatform === '4' ? '4' : '7';
  const fromCoach = KYN_COACHES.find((c) => c.code === inboundCoach) ?? KYN_COACHES[6];
  const toCoach = KYN_COACHES.find((c) => c.code === outboundCoach) ?? KYN_COACHES[7];
  const sameIsland = fromKey === toKey;
  const fobM = Math.abs(fromCoach.positionMeters - 330) + Math.abs(toCoach.positionMeters - 330) <= Math.abs(fromCoach.positionMeters - 155) + Math.abs(toCoach.positionMeters - 155) ? 330 : 155;

  const toX = (m: number) => 95 + (m / 585) * 760;
  const rowY: Record<string, number> = { '1A': 66, '2': 142, '4': 218, '7': 294 };
  const routeColor = risk.level === 'LIKELY_INFEASIBLE' ? '#c53636' : risk.level === 'HIGH_RISK' ? '#c95c1a' : risk.level === 'CAUTION' ? '#b08214' : '#145c46';

  const pathD = sameIsland
    ? `M ${toX(fromCoach.positionMeters)} ${rowY[fromKey] + 15} L ${toX(toCoach.positionMeters)} ${rowY[toKey] + 15}`
    : `M ${toX(fromCoach.positionMeters)} ${rowY[fromKey] + 15} L ${toX(fobM)} ${rowY[fromKey] + 15} L ${toX(fobM)} ${rowY[toKey] + 15} L ${toX(toCoach.positionMeters)} ${rowY[toKey] + 15}`;

  return (
    <div className="fm-card" style={{ overflowX: 'auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginBottom: 12, flexWrap: 'wrap' }}>
        <div>
          <h3 className="fm-card__title">Kalyan Junction (KYN) — Architectural Scale Plan & Gaps</h3>
          <p className="fm-card__sub">Real measured platform lengths, left/right track gaps, and vertical platform-to-footboard gaps</p>
        </div>
        <span className="fm-pill" style={{ background: risk.bg, color: risk.color }}>
          {transfer.walkDistanceM}m total walk · {formatDuration(bufferSec)} buffer
        </span>
      </div>

      <svg viewBox="0 0 900 370" style={{ width: '100%', minWidth: 680, height: 'auto', display: 'block' }} role="img" aria-label="Scale top-down diagram of Kalyan Junction platforms and walking route">
        {/* Meter ruler */}
        <line x1="95" y1="30" x2="855" y2="30" stroke="#9aa6a0" strokeWidth="1.5" />
        {[0, 100, 200, 300, 400, 500, 585].map((m) => (
          <g key={m}>
            <line x1={toX(m)} y1="24" x2={toX(m)} y2="36" stroke="#6f7c75" strokeWidth="1.5" />
            <text x={toX(m)} y="18" textAnchor="middle" fontSize="10.5" fontWeight="700" fill="#53625b">{m}m</text>
          </g>
        ))}

        {/* Track gaps between platforms */}
        {[118, 194, 270].map((y, idx) => (
          <g key={y}>
            <rect x="95" y={y - 12} width="760" height="24" fill="#eceae3" rx="3" />
            <line x1="95" y1={y - 5} x2="855" y2={y - 5} stroke="#a6ada8" strokeWidth="1.5" strokeDasharray="6 5" />
            <line x1="95" y1={y + 5} x2="855" y2={y + 5} stroke="#a6ada8" strokeWidth="1.5" strokeDasharray="6 5" />
            <text x="862" y={y + 4} fontSize="9.5" fontWeight="700" fill="#717f78">
              {idx === 0 ? '4.8m' : idx === 1 ? '9.2m' : '9.4m'}
            </text>
          </g>
        ))}

        {/* Foot Over Bridges */}
        {[155, 330].map((fm) => (
          <g key={fm}>
            <rect x={toX(fm) - 10} y="56" width="20" height="278" rx="4" fill={fm === fobM && !sameIsland ? 'rgba(20,87,70,0.16)' : 'rgba(130,145,140,0.14)'} stroke={fm === fobM && !sameIsland ? '#145746' : '#94a29d'} strokeDasharray="4 3" />
            <text x={toX(fm)} y="349" textAnchor="middle" fontSize="9.5" fontWeight="700" fill="#3a4c45">{fm === 155 ? 'West FOB' : 'Central FOB'}</text>
          </g>
        ))}

        {/* Island Platforms */}
        {KYN_PLATFORMS.map((pf) => {
          const startM = pf.id === '2' ? 110 : 0;
          const x = toX(startM);
          const w = (pf.lengthM / 585) * 760;
          const y = rowY[pf.id];
          const isIn = pf.id === fromKey;
          const isOut = pf.id === toKey;
          return (
            <g key={pf.id}>
              <text x="84" y={y + 13} textAnchor="end" fontSize="11.5" fontWeight="800" fill={isIn ? '#145746' : isOut ? '#224472' : '#2f3d37'}>{pf.label}</text>
              <text x="84" y={y + 27} textAnchor="end" fontSize="9.5" fill="#6f7c75">±{pf.verticalGapCm}cm gap</text>
              <rect x={x} y={y} width={w} height="30" rx="6" fill={isIn ? '#dcebe2' : isOut ? '#dbe4f2' : '#f1f0ea'} stroke={isIn ? '#145746' : isOut ? '#224472' : '#c7cec8'} strokeWidth={isIn || isOut ? 2 : 1.2} />
              <text x={x + w - 8} y={y + 19} textAnchor="end" fontSize="9.5" fontWeight="700" fill="#52625b">{pf.lengthM}m</text>
            </g>
          );
        })}

        {/* Walking path */}
        <path d={pathD} fill="none" stroke={routeColor} strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />

        {/* Inbound & Outbound coach pins */}
        <circle cx={toX(fromCoach.positionMeters)} cy={rowY[fromKey] + 15} r="8" fill="#145746" stroke="#fff" strokeWidth="2.5" />
        <text x={toX(fromCoach.positionMeters)} y={rowY[fromKey] - 6} textAnchor="middle" fontSize="10" fontWeight="800" fill="#145746">Alight {fromCoach.code}</text>

        <circle cx={toX(toCoach.positionMeters)} cy={rowY[toKey] + 15} r="8" fill="#224472" stroke="#fff" strokeWidth="2.5" />
        <text x={toX(toCoach.positionMeters)} y={rowY[toKey] + 46} textAnchor="middle" fontSize="10" fontWeight="800" fill="#224472">Board {toCoach.code}</text>
      </svg>

      <div className="fm-grid-4" style={{ marginTop: 14 }}>
        <div className="fm-kpi"><div className="fm-kpi__label">Horizontal track gap</div><div className="fm-kpi__val" style={{ fontSize: 19 }}>4.8–9.4m</div><div className="fm-kpi__sub">Between island decks</div></div>
        <div className="fm-kpi"><div className="fm-kpi__label">Vertical step gap</div><div className="fm-kpi__val" style={{ fontSize: 19 }}>15–18cm</div><div className="fm-kpi__sub">Platform to coach footboard</div></div>
        <div className="fm-kpi"><div className="fm-kpi__label">Along-platform walk</div><div className="fm-kpi__val" style={{ fontSize: 19 }}>{transfer.alongDistanceM}m</div><div className="fm-kpi__sub">Coach {inboundCoach} ↔ {outboundCoach}</div></div>
        <div className="fm-kpi"><div className="fm-kpi__label">Cross-track FOB</div><div className="fm-kpi__val" style={{ fontSize: 19 }}>{transfer.crossDistanceM}m</div><div className="fm-kpi__sub">{transfer.fobName}</div></div>
      </div>
    </div>
  );
}