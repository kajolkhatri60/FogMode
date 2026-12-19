import { Accessibility, ArrowRight, Briefcase, Compass, MapPin, Users } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useState } from 'react';
import { KYN_COACHES, Luggage, Mobility, Familiarity, classifyRisk, formatDuration } from '../data/fogmodeData';
import { useJourney } from '../context/JourneyContext';

export function JourneySetupPage() {
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState('');
  const {
    candidate, profile, setProfile,
    inboundPlatform, setInboundPlatform, outboundPlatform, setOutboundPlatform,
    inboundCoach, setInboundCoach, outboundCoach, setOutboundCoach,
    transfer, availableSec, bufferSec, createTrackedJourney,
  } = useJourney();

  const risk = classifyRisk(bufferSec);

  const mobilityOpts: { key: Mobility; label: string; desc: string }[] = [
    { key: 'STANDARD', label: 'Standard pace', desc: '1.05 m/s avg walk speed' },
    { key: 'SLOW_WALKING', label: 'Unrushed / Seniors', desc: '0.78 m/s · wider margin' },
    { key: 'WHEELCHAIR', label: 'Wheelchair / Step-free', desc: 'Forces lifts & ramps only' },
  ];

  const luggageOpts: { key: Luggage; label: string; desc: string }[] = [
    { key: 'NONE', label: 'Hands-free', desc: 'No speed penalty' },
    { key: 'LIGHT', label: 'Backpack / Cabin', desc: '−7% pace adjustment' },
    { key: 'HEAVY', label: 'Heavy suitcases', desc: '−18% pace · +25s alight' },
  ];

  const familiarityOpts: { key: Familiarity; label: string; desc: string }[] = [
    { key: 'FAMILIAR', label: 'Know this station', desc: 'Minimal wayfinding buffer' },
    { key: 'FIRST_VISIT', label: 'First visit to KYN', desc: 'Adds signage / orientation time' },
  ];

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <span className="fm-header__eyebrow">Journey Setup · Personalized Transfer Model</span>
          <h1>Configure mobility, luggage & coaches</h1>
          <p>
            FogMode estimates transfer time for <b>you</b> — not a generic 5-minute assumption. Adjust your coach position and profile to see the real walking requirement at Kalyan Junction.
          </p>
        </div>
        <span className="fm-pill" style={{ background: risk.bg, color: risk.color }}>
          <span className="fm-dot" /> Live estimate: {formatDuration(transfer.guidedTotalSec)} required
        </span>
      </div>

      <div className="fm-split-main">
        <div style={{ display: 'grid', gap: 16 }}>
          {/* Mobility */}
          <div className="fm-card">
            <h3 className="fm-card__title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Accessibility size={17} color="#145746" /> Mobility & Walking Pace
            </h3>
            <p className="fm-card__sub" style={{ marginBottom: 12 }}>Wheelchair automatically excludes staircases before routing.</p>
            <div className="fm-grid-3">
              {mobilityOpts.map((opt) => {
                const active = profile.mobility === opt.key;
                return (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => setProfile({ ...profile, mobility: opt.key, avoidStairs: opt.key === 'WHEELCHAIR' ? true : profile.avoidStairs })}
                    style={{
                      textAlign: 'left', padding: '13px 14px', borderRadius: 11, cursor: 'pointer',
                      border: `1.5px solid ${active ? '#145746' : '#dfe3dc'}`,
                      background: active ? '#e9f3ee' : '#fffefa',
                    }}
                  >
                    <strong style={{ display: 'block', fontSize: 13, color: active ? '#0a2f25' : 'var(--ink)' }}>{opt.label}</strong>
                    <span style={{ display: 'block', fontSize: 11.5, color: 'var(--muted)', marginTop: 3 }}>{opt.desc}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Luggage & Familiarity */}
          <div className="fm-grid-2">
            <div className="fm-card">
              <h3 className="fm-card__title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Briefcase size={16} color="#145746" /> Luggage Load
              </h3>
              <div style={{ display: 'grid', gap: 8, marginTop: 12 }}>
                {luggageOpts.map((opt) => {
                  const active = profile.luggage === opt.key;
                  return (
                    <button
                      key={opt.key}
                      type="button"
                      onClick={() => setProfile({ ...profile, luggage: opt.key })}
                      style={{
                        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                        padding: '10px 13px', borderRadius: 10, cursor: 'pointer', textAlign: 'left',
                        border: `1.5px solid ${active ? '#145746' : '#dfe3dc'}`,
                        background: active ? '#e9f3ee' : '#fffefa',
                      }}
                    >
                      <strong style={{ fontSize: 12.5 }}>{opt.label}</strong>
                      <span style={{ fontSize: 11, color: 'var(--muted)' }}>{opt.desc}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="fm-card">
              <h3 className="fm-card__title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Compass size={16} color="#145746" /> Station Familiarity & Group
              </h3>
              <div style={{ display: 'grid', gap: 8, marginTop: 12 }}>
                {familiarityOpts.map((opt) => {
                  const active = profile.stationFamiliarity === opt.key;
                  return (
                    <button
                      key={opt.key}
                      type="button"
                      onClick={() => setProfile({ ...profile, stationFamiliarity: opt.key })}
                      style={{
                        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                        padding: '10px 13px', borderRadius: 10, cursor: 'pointer', textAlign: 'left',
                        border: `1.5px solid ${active ? '#145746' : '#dfe3dc'}`,
                        background: active ? '#e9f3ee' : '#fffefa',
                      }}
                    >
                      <strong style={{ fontSize: 12.5 }}>{opt.label}</strong>
                      <span style={{ fontSize: 11, color: 'var(--muted)' }}>{opt.desc}</span>
                    </button>
                  );
                })}
                <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '9px 13px', borderRadius: 10, background: '#f4f5f0', border: '1px solid var(--line)', fontSize: 12.5 }}>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontWeight: 600 }}>
                    <Users size={14} color="#145746" /> Party size
                  </span>
                  <select
                    value={profile.partySize}
                    onChange={(e) => setProfile({ ...profile, partySize: Number(e.target.value) })}
                    style={{ border: '1px solid #cbd3cc', borderRadius: 6, padding: '3px 8px', background: '#fff', fontWeight: 700 }}
                  >
                    {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} {n === 1 ? 'traveller' : 'travellers'}</option>)}
                  </select>
                </label>
              </div>
            </div>
          </div>

          {/* Interactive Coach Position Strips (RailRadar / m-Indicator inspired) */}
          <div className="fm-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
              <h3 className="fm-card__title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <MapPin size={16} color="#145746" /> Alight Coach — {candidate.inbound.trainNumber} (PF {inboundPlatform})
              </h3>
              <select value={inboundPlatform} onChange={(e) => setInboundPlatform(e.target.value)} style={{ border: '1px solid #cfd6d0', borderRadius: 7, padding: '5px 10px', fontSize: 12, fontWeight: 600 }}>
                <option value="1A">Platform 1 / 1A</option>
                <option value="2">Platform 2 / 3</option>
                <option value="4">Platform 4 / 5</option>
                <option value="7">Platform 6 / 7</option>
              </select>
            </div>
            <div className="coach-strip">
              {KYN_COACHES.slice(0, 12).map((c) => (
                <button
                  key={c.code}
                  type="button"
                  className={`coach-chip coach-chip--${c.type.toLowerCase()}${inboundCoach === c.code ? ' coach-chip--active' : ''}`}
                  onClick={() => setInboundCoach(c.code)}
                >
                  {c.code}
                  <span>{c.positionMeters}m</span>
                </button>
              ))}
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, margin: '18px 0 10px' }}>
              <h3 className="fm-card__title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <MapPin size={16} color="#224472" /> Boarding Coach — {candidate.outbound.trainNumber} (PF {outboundPlatform})
              </h3>
              <select value={outboundPlatform} onChange={(e) => setOutboundPlatform(e.target.value)} style={{ border: '1px solid #cfd6d0', borderRadius: 7, padding: '5px 10px', fontSize: 12, fontWeight: 600 }}>
                <option value="1A">Platform 1 / 1A</option>
                <option value="2">Platform 2 / 3</option>
                <option value="4">Platform 4 / 5</option>
                <option value="7">Platform 6 / 7</option>
              </select>
            </div>
            <div className="coach-strip">
              {KYN_COACHES.slice(0, 12).map((c) => (
                <button
                  key={c.code}
                  type="button"
                  className={`coach-chip coach-chip--${c.type.toLowerCase()}${outboundCoach === c.code ? ' coach-chip--active' : ''}`}
                  onClick={() => setOutboundCoach(c.code)}
                >
                  {c.code}
                  <span>{c.positionMeters}m</span>
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Live Transfer Calculation Summary */}
        <aside style={{ display: 'grid', gap: 14 }}>
          <div className="fm-card fm-card--dark">
            <span className="fm-header__eyebrow" style={{ color: '#e2c580' }}>Personalized Assessment Preview</span>
            <div style={{ fontSize: 34, fontWeight: 800, marginTop: 8, letterSpacing: '-0.03em', fontVariantNumeric: 'tabular-nums' }}>
              {formatDuration(transfer.guidedTotalSec)}
            </div>
            <p className="fm-card__sub" style={{ marginTop: 4 }}>
              Estimated guided transfer from PF {inboundPlatform} ({inboundCoach}) to PF {outboundPlatform} ({outboundCoach}) via {transfer.fobName}.
            </p>

            <div style={{ display: 'grid', gap: 9, marginTop: 18, paddingTop: 14, borderTop: '1px solid rgba(255,255,255,0.12)', fontSize: 12.5 }}>
              {[
                ['Safe alighting', formatDuration(transfer.alightSec)],
                [`Walking ${transfer.walkDistanceM}m`, formatDuration(transfer.walkSec)],
                [transfer.usesLift ? 'Lift wait & travel' : 'FOB stairs / climb', formatDuration(transfer.bridgeSec)],
                ['Boarding margin', formatDuration(transfer.boardingSec)],
                ['Window available', formatDuration(availableSec)],
              ].map(([k, v]) => (
                <div key={k} style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'rgba(235,243,238,0.72)' }}>{k}</span>
                  <strong>{v}</strong>
                </div>
              ))}
            </div>

            <div style={{ marginTop: 16, padding: '11px 13px', borderRadius: 10, background: 'rgba(255,255,255,0.08)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: 12 }}>Expected buffer</span>
              <strong style={{ fontSize: 15, color: bufferSec >= 0 ? '#78e3a8' : '#ff9885' }}>{formatDuration(bufferSec)}</strong>
            </div>

            <div style={{ display: 'grid', gap: 8, marginTop: 18 }}>
              {createError && <p role="alert" style={{ color: '#a82c2c', fontSize: 12 }}>{createError}</p>}
              <button type="button" className="button" style={{ background: '#d4b472', color: '#0a2f25', width: '100%' }} disabled={creating} onClick={async () => {
                setCreating(true);
                setCreateError('');
                try { await createTrackedJourney(); navigate('/active'); }
                catch (error) { setCreateError(error instanceof Error ? error.message : 'Could not start monitoring.'); }
                finally { setCreating(false); }
              }}>
                {creating ? 'Starting monitoring…' : 'Start Active Monitoring'} <ArrowRight size={15} />
              </button>
              <button type="button" className="button" style={{ background: 'rgba(255,255,255,0.1)', color: '#fff', width: '100%' }} onClick={() => navigate('/stations')}>
                Preview Route in 3D Station
              </button>
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}
