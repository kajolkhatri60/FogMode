import { useEffect, useState } from 'react';
import { ArrowRight, Bell, Clock3, Compass, Layers, Route, Share2, ShieldAlert, ShieldCheck, TrainFront } from 'lucide-react';
import { Link } from 'react-router-dom';
import { addMinutesHHMM, classifyRisk, formatDuration } from '../data/fogmodeData';
import { useJourney } from '../context/JourneyContext';
import { LiveTrainMap } from '../components/maps/LiveTrainMap';
import { getJourney, ApiError, endJourney, submitPassengerFeedback } from '../api/client';

export function ActiveJourneyPage() {
  const {
    candidate, inboundPlatform, outboundPlatform, inboundCoach, outboundCoach,
    inboundDelayMin, setInboundDelayMin, outboundDelayMin, setOutboundDelayMin,
    transfer, availableSec, bufferSec, bufferMinSec, bufferMaxSec,
    activeJourney, setActiveJourney, journeyId,
  } = useJourney();
  const [backendError, setBackendError] = useState('');
  const [ending, setEnding] = useState(false);
  const [feedbackCondition, setFeedbackCondition] = useState<'CROWDED' | 'CLOSED' | 'LIFT_UNAVAILABLE'>('CROWDED');

  useEffect(() => {
    if (!journeyId) return;
    let stopped = false;
    let timer: number | undefined;
    const refresh = async () => {
      if (document.hidden || !navigator.onLine) return;
      try {
        const latest = await getJourney(journeyId);
        if (!stopped) { setActiveJourney(latest); setBackendError(''); }
      } catch (error) {
        if (!stopped) setBackendError(error instanceof ApiError ? error.message : 'Unable to refresh this journey from the API.');
      }
    };
    void refresh();
    const onVisibility = () => { if (!document.hidden) void refresh(); };
    document.addEventListener('visibilitychange', onVisibility);
    timer = window.setInterval(() => { void refresh(); }, 30_000);
    return () => { stopped = true; window.clearInterval(timer); document.removeEventListener('visibilitychange', onVisibility); };
  }, [journeyId]);

  const risk = classifyRisk(bufferSec);
  const expectedInboundArr = addMinutesHHMM(candidate.inbound.scheduledArrival, inboundDelayMin);
  const expectedOutboundDep = addMinutesHHMM(candidate.outbound.scheduledDeparture, outboundDelayMin);
  const latestFeasibleArr = addMinutesHHMM(expectedOutboundDep, -Math.round(transfer.guidedTotalSec / 60));
  const conservativeDeadline = addMinutesHHMM(expectedOutboundDep, -Math.round((transfer.guidedTotalSec + 180) / 60));
  const porterDeadline = addMinutesHHMM(expectedInboundArr, -10);

  const mapPct = (sec: number) => Math.max(0, Math.min(100, ((sec + 900) / 2100) * 100));
  const zeroPct = mapPct(0);
  const rangeLeft = mapPct(bufferMinSec);
  const rangeWidth = Math.max(4, mapPct(bufferMaxSec) - rangeLeft);

  const reasons = [
    inboundDelayMin > 0
      ? { code: 'INBOUND_DELAY', text: `Inbound train ${candidate.inbound.trainNumber} is expected ${inboundDelayMin} min late.` }
      : { code: 'INBOUND_ON_TIME', text: `Inbound train ${candidate.inbound.trainNumber} is currently running on schedule.` },
    bufferSec <= 180
      ? { code: 'SHORT_TRANSFER_BUFFER', text: `Only ${formatDuration(bufferSec)} of estimated spare time across ${transfer.walkDistanceM}m.` }
      : { code: 'ADEQUATE_BUFFER', text: `${formatDuration(bufferSec)} estimated buffer after ${transfer.fobName} crossing.` },
    bufferMinSec < 0
      ? { code: 'TIMING_UNCERTAIN', text: 'Plausible later arrivals could make this transfer infeasible. Review Plan B early.' }
      : { code: 'ROBUST_WINDOW', text: 'Transfer remains feasible across the modeled arrival uncertainty window.' },
  ];

  const scenarioLabel =
    risk.level === 'LIKELY_INFEASIBLE' ? 'Switch to Plan B immediately'
    : risk.level === 'HIGH_RISK' ? 'Review rescue options & prepare to alight early'
    : risk.level === 'CAUTION' ? 'Head to coach door 5 min before KYN'
    : 'Continue normally — next check in 2 min';

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <span className="fm-header__eyebrow">Active Journey Dashboard · Decision Engine</span>
          <h1>{candidate.inbound.fromName} → {candidate.outbound.toName}</h1>
          <p>Via <b>{candidate.connectionName} ({candidate.connectionStation})</b> · Single consolidated monitoring view combining both legs, uncertainty range, and backward deadlines.</p>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
          <span className="fm-pill fm-pill--replay"><span className="fm-dot fm-dot--pulse" /> REPLAY · Simulated</span>
          <span className="fm-pill fm-pill--fresh">Updated 1 min ago</span>
        </div>
      </div>

      {journeyId && (
        <section className="fm-card" style={{ marginBottom: 18, borderColor: '#b9d9c7' }} aria-live="polite">
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
            <div>
              <strong>Connected to AWS journey API</strong>
              <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 4 }}>Journey {journeyId} · {activeJourney?.status ?? 'Loading'} · {activeJourney?.data_mode ?? 'Loading assessment'}</div>
            </div>
            {activeJourney && <span className="fm-pill">Backend risk: {activeJourney.assessment.risk_level}</span>}
          </div>
          {activeJourney && <p style={{ margin: '10px 0 0', fontSize: 13 }}>Backend recommendation: <b>{activeJourney.assessment.recommended_action.replaceAll('_', ' ')}</b> · Buffer {activeJourney.assessment.buffer_seconds == null ? 'Unknown' : formatDuration(activeJourney.assessment.buffer_seconds)}</p>}
          {activeJourney?.assessment.reasons.length ? <ul style={{ margin: '8px 0 0', fontSize: 12 }}>{activeJourney.assessment.reasons.map((reason) => <li key={reason.code}>{reason.code}: {reason.message}</li>)}</ul> : null}
          {backendError && <p role="alert" style={{ color: '#a82c2c', marginBottom: 0 }}>{backendError}</p>}
          {activeJourney?.status === 'ACTIVE' && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 12 }}>
            {(['COMPLETED', 'CANCELLED'] as const).map((status) => <button key={status} type="button" className="button button--outline" disabled={ending} onClick={async () => {
              setEnding(true); setBackendError('');
              try { setActiveJourney(await endJourney(activeJourney, status)); }
              catch (error) { setBackendError(error instanceof ApiError ? error.message : 'Could not update journey status.'); }
              finally { setEnding(false); }
            }}>{ending ? 'Saving…' : `Mark ${status.toLowerCase()}`}</button>)}
          </div>}
          {activeJourney?.status === 'ACTIVE' && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginTop: 12, paddingTop: 10, borderTop: '1px solid var(--line)' }}>
            <label style={{ fontSize: 12 }}>Report a station condition
              <select value={feedbackCondition} onChange={(event) => setFeedbackCondition(event.target.value as typeof feedbackCondition)} style={{ marginLeft: 8 }}>
                <option value="CROWDED">Crowded</option><option value="CLOSED">Area closed</option><option value="LIFT_UNAVAILABLE">Lift unavailable</option>
              </select>
            </label>
            <button type="button" className="button button--outline" disabled={ending} onClick={async () => {
              setEnding(true); setBackendError('');
              try {
                const response = await submitPassengerFeedback(activeJourney.journey_id, {
                  type: 'STATION_CONDITION', station_code: activeJourney.connection_station,
                  observed_at: new Date().toISOString(), condition: feedbackCondition,
                });
                setBackendError(response.message);
              } catch (error) { setBackendError(error instanceof ApiError ? error.message : 'Could not submit the observation.'); }
              finally { setEnding(false); }
            }}>Send observation</button>
          </div>}
        </section>
      )}

      <section className="fm-card fm-card--dark" style={{ marginBottom: 18 }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 20, alignItems: 'center' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
              <span className="fm-pill" style={{ background: risk.bg, color: risk.color }}>
                {bufferSec < 180 ? <ShieldAlert size={12} /> : <ShieldCheck size={12} />}
                {risk.label}
              </span>
              <span style={{ fontSize: 11, color: 'rgba(235,243,238,0.72)' }}>Method: INTERVAL · Evidence: LIMITED</span>
            </div>
            <div style={{ fontSize: 'clamp(34px, 4vw, 48px)', fontWeight: 800, letterSpacing: '-0.03em', lineHeight: 1, fontVariantNumeric: 'tabular-nums' }}>
              {formatDuration(bufferSec)}
              <span style={{ fontSize: 15, fontWeight: 600, color: 'rgba(235,243,238,0.7)', marginLeft: 10 }}>connection buffer</span>
            </div>
            <p style={{ margin: '10px 0 0', fontSize: 13.5, color: '#e6ece8', lineHeight: 1.5 }}>
              <strong>Recommended action:</strong> {scenarioLabel}
            </p>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 10 }}>
            {[
              ['Available window', formatDuration(availableSec)],
              ['Required transfer', formatDuration(transfer.guidedTotalSec)],
              ['Latest feasible arr.', `${latestFeasibleArr} IST`],
              ['Porter request cutoff', `${porterDeadline} IST`],
            ].map(([k, v]) => (
              <div key={k} style={{ padding: '11px 13px', borderRadius: 10, background: 'rgba(255,255,255,0.08)', border: '1px solid rgba(255,255,255,0.08)' }}>
                <div style={{ fontSize: 10, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.07em', color: 'rgba(235,243,238,0.65)' }}>{k}</div>
                <div style={{ fontSize: 17, fontWeight: 800, marginTop: 4, fontVariantNumeric: 'tabular-nums' }}>{v}</div>
              </div>
            ))}
          </div>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 9, marginTop: 18, paddingTop: 15, borderTop: '1px solid rgba(255,255,255,0.12)' }}>
          <Link to="/rescue" className="button" style={{ background: '#d4b472', color: '#0a2f25', minHeight: 40, fontSize: 12.5 }}>
            <Route size={14} /> Review Plan B & Rescue <ArrowRight size={14} />
          </Link>
          <Link to="/stations" className="button" style={{ background: 'rgba(255,255,255,0.12)', color: '#fff', minHeight: 40, fontSize: 12.5 }}>
            <Layers size={14} /> Open 3D Station Route
          </Link>
          <Link to="/shared" className="button" style={{ background: 'rgba(255,255,255,0.08)', color: '#e9f0ec', minHeight: 40, fontSize: 12.5 }}>
            <Share2 size={14} /> Share Family Tracking
          </Link>
        </div>
      </section>

      <div className="fm-split-main">
        <div style={{ display: 'grid', gap: 16 }}>
          <div className="fm-grid-2">
            <div className="fm-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                <span className="fm-pill fm-pill--fresh">INBOUND · RUNNING</span>
                <span style={{ fontSize: 11, fontWeight: 700, color: inboundDelayMin > 15 ? '#b44816' : '#145c46' }}>
                  {inboundDelayMin > 0 ? `+${inboundDelayMin} min delay` : 'On time'}
                </span>
              </div>
              <h3 className="fm-card__title"><TrainFront size={15} style={{ display: 'inline', verticalAlign: -2, marginRight: 6, color: '#145746' }} />{candidate.inbound.trainNumber} · {candidate.inbound.trainName}</h3>
              <div style={{ fontSize: 22, fontWeight: 800, margin: '8px 0 4px', fontVariantNumeric: 'tabular-nums' }}>{expectedInboundArr} <span style={{ fontSize: 12, fontWeight: 500, color: 'var(--muted)' }}>est. arrival (sched {candidate.inbound.scheduledArrival})</span></div>
              <div style={{ fontSize: 12.5, color: '#45544d' }}>PF <b>{inboundPlatform}</b> · Coach <b>{inboundCoach}</b> · Provenance: PREDICTED</div>
            </div>

            <div className="fm-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                <span className="fm-pill fm-pill--timetable">OUTBOUND · {candidate.outbound.status}</span>
                <span style={{ fontSize: 11, fontWeight: 700, color: '#224472' }}>
                  {outboundDelayMin > 0 ? `+${outboundDelayMin} min delay` : 'On schedule'}
                </span>
              </div>
              <h3 className="fm-card__title"><TrainFront size={15} style={{ display: 'inline', verticalAlign: -2, marginRight: 6, color: '#224472' }} />{candidate.outbound.trainNumber} · {candidate.outbound.trainName}</h3>
              <div style={{ fontSize: 22, fontWeight: 800, margin: '8px 0 4px', fontVariantNumeric: 'tabular-nums' }}>{expectedOutboundDep} <span style={{ fontSize: 12, fontWeight: 500, color: 'var(--muted)' }}>est. departure (sched {candidate.outbound.scheduledDeparture})</span></div>
              <div style={{ fontSize: 12.5, color: '#45544d' }}>PF <b>{outboundPlatform}</b> · Coach <b>{outboundCoach}</b> · Dest. {candidate.destinationArrival}</div>
            </div>
          </div>

          <div className="fm-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
              <div>
                <h3 className="fm-card__title">Buffer Uncertainty Range (Interval Fallback)</h3>
                <p className="fm-card__sub">Plausible inbound arrival −2/+5m, outbound ±2m, and transfer range −2/+3m. Zero line marks missed connection.</p>
              </div>
              <strong style={{ fontSize: 13, color: risk.color, fontVariantNumeric: 'tabular-nums' }}>
                {formatDuration(bufferMinSec)} to {formatDuration(bufferMaxSec)}
              </strong>
            </div>

            <div className="buffer-track" style={{ height: 18 }}>
              <div
                className="buffer-track__fill"
                style={{
                  left: `${rangeLeft}%`,
                  width: `${rangeWidth}%`,
                  background: bufferMinSec < 0 ? 'linear-gradient(90deg, #d94848 0%, #e09128 60%, #2ca36b 100%)' : '#2ca36b',
                  opacity: 0.9,
                }}
              />
              <div style={{ position: 'absolute', top: 0, bottom: 0, left: `${zeroPct}%`, width: 2.5, background: '#111d18' }} title="0 min threshold" />
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 6, fontSize: 10.5, color: 'var(--muted)', fontVariantNumeric: 'tabular-nums' }}>
              <span>−15m (Missed)</span>
              <span style={{ fontWeight: 700, color: '#111d18' }}>0m cutoff</span>
              <span>Conservative arr: {conservativeDeadline}</span>
              <span>+20m (Safe)</span>
            </div>
          </div>

          <div className="fm-card" style={{ padding: 14 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, padding: '0 4px' }}>
              <h3 className="fm-card__title" style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                <Compass size={16} color="#145746" /> Live Train Approach Radar
              </h3>
              <Link to="/stations" style={{ fontSize: 12, fontWeight: 700, color: 'var(--green)', textDecoration: 'none' }}>
                Expand full map & 3D →
              </Link>
            </div>
            <LiveTrainMap compact />
          </div>
        </div>

        <aside style={{ display: 'grid', gap: 14 }}>
          <div className="fm-card">
            <h3 className="fm-card__title" style={{ marginBottom: 4 }}>Simulate Delay Changes</h3>
            <p className="fm-card__sub" style={{ marginBottom: 14 }}>Move sliders to watch FogMode&apos;s risk FSM and alert policy recalculate live.</p>

            <label style={{ display: 'grid', gap: 6, marginBottom: 14, fontSize: 12.5 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>Inbound {candidate.inbound.trainNumber} delay</span>
                <strong style={{ color: inboundDelayMin > 25 ? '#b44816' : '#145c46' }}>+{inboundDelayMin} min</strong>
              </div>
              <input type="range" min={0} max={50} value={inboundDelayMin} onChange={(e) => setInboundDelayMin(Number(e.target.value))} style={{ accentColor: '#145746' }} />
            </label>

            <label style={{ display: 'grid', gap: 6, fontSize: 12.5 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>Outbound {candidate.outbound.trainNumber} delay</span>
                <strong style={{ color: '#224472' }}>+{outboundDelayMin} min</strong>
              </div>
              <input type="range" min={0} max={35} value={outboundDelayMin} onChange={(e) => setOutboundDelayMin(Number(e.target.value))} style={{ accentColor: '#224472' }} />
            </label>
          </div>

          <div className="fm-card">
            <h3 className="fm-card__title" style={{ display: 'flex', alignItems: 'center', gap: 7, marginBottom: 10 }}>
              <Bell size={15} color="#145746" /> Explainable Reason Codes
            </h3>
            <div style={{ display: 'grid', gap: 9 }}>
              {reasons.map((r) => (
                <div key={r.code} style={{ padding: '10px 12px', borderRadius: 10, background: '#f5f6f1', border: '1px solid var(--line)' }}>
                  <div style={{ fontSize: 9.5, fontWeight: 800, letterSpacing: '0.08em', color: 'var(--green)' }}>{r.code}</div>
                  <div style={{ fontSize: 12.5, color: '#2b3a33', marginTop: 2, lineHeight: 1.45 }}>{r.text}</div>
                </div>
              ))}
            </div>
          </div>

          <div className="fm-card">
            <h3 className="fm-card__title" style={{ display: 'flex', alignItems: 'center', gap: 7, marginBottom: 8 }}>
              <Clock3 size={15} color="#145746" /> Alert Policy (FSM)
            </h3>
            <p style={{ margin: 0, fontSize: 12, color: 'var(--muted)', lineHeight: 1.55 }}>
              Hysteresis prevents duplicate flickering notifications near thresholds. Alerts escalate only on material risk change, platform change, or approaching intervention deadline.
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}
