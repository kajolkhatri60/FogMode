import { useEffect, useState } from 'react';
import { ArrowRight, CheckCircle2, Compass, ShieldAlert, TrainFront, UserCheck } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { RescueOption, formatDuration } from '../data/fogmodeData';
import { useJourney } from '../context/JourneyContext';
import { ApiError, createPorterBooking, getJourney, getPorterBooking, getRescuePlan, switchJourney, updatePorterBooking, verifyPorterBooking } from '../api/client';
import type { PorterBooking } from '../api/client';
import type { RescueResponse } from '../api/types';

type BackendRescueOption = {
  option_id: string; title: string; kind: string; feasible: boolean;
  buffer_seconds: number | null; summary: string; caveat: string;
  departure_at: string | null; train_number: string | null;
};

export function RescuePlanBPage() {
  const navigate = useNavigate();
  const { candidate, transfer, availableSec, switchToAlternative, journeyId, activeJourney, setActiveJourney } = useJourney();
  const [switchedId, setSwitchedId] = useState<string | null>(null);
  const [porterNote, setPorterNote] = useState('');
  const [backendPlan, setBackendPlan] = useState<RescueResponse | null>(null);
  const [backendError, setBackendError] = useState('');
  const [switching, setSwitching] = useState(false);
  const [porterBooking, setPorterBooking] = useState<PorterBooking | null>(null);
  const [porterOtp, setPorterOtp] = useState('');

  useEffect(() => {
    if (!journeyId) return;
    Promise.all([getRescuePlan(journeyId), getJourney(journeyId)]).then(([plan, journey]) => {
      setBackendPlan(plan);
      setActiveJourney(journey);
    }).catch((error: unknown) => {
      setBackendError(error instanceof ApiError ? error.message : 'Could not load rescue options from AWS.');
    });
  }, [journeyId]);

  const options: RescueOption[] = [
    {
      id: 'opt_unguided',
      kind: 'NAVIGATION',
      title: 'Unguided transfer (baseline)',
      subtitle: 'No station routing or coach alignment',
      transferSec: transfer.unguidedTotalSec,
      bufferSec: availableSec - transfer.unguidedTotalSec,
      feasibility: availableSec - transfer.unguidedTotalSec >= 120 ? 'FEASIBLE' : availableSec - transfer.unguidedTotalSec >= 0 ? 'UNCERTAIN' : 'INFEASIBLE',
      availability: 'NOT_REQUIRED',
      reason: 'Includes orientation time for unfamiliar layout and slower stair navigation.',
    },
    {
      id: 'opt_guided',
      kind: 'NAVIGATION',
      title: `Guided route via ${transfer.fobName}`,
      subtitle: `${transfer.walkDistanceM}m optimal verified path · Voice cues`,
      transferSec: transfer.guidedTotalSec,
      bufferSec: availableSec - transfer.guidedTotalSec,
      feasibility: availableSec - transfer.guidedTotalSec >= 240 ? 'FEASIBLE' : availableSec - transfer.guidedTotalSec >= 0 ? 'UNCERTAIN' : 'INFEASIBLE',
      availability: 'NOT_REQUIRED',
      reason: 'Minimizes distance using Dijkstra routing across allowed station paths.',
    },
    {
      id: 'opt_porter',
      kind: 'PORTER',
      title: 'Guided + Assistance (Prototype)',
      subtitle: 'Simulated porter meet-up at alighting coach',
      transferSec: Math.max(300, transfer.guidedTotalSec - 130),
      bufferSec: availableSec - Math.max(300, transfer.guidedTotalSec - 130),
      feasibility: 'UNAVAILABLE',
      availability: 'UNKNOWN',
      reason: 'No confirmed live assistance provider integrated. FogMode never presents simulated porters as confirmed bookings.',
      deadlineLabel: 'Prototype only',
    },
    {
      id: 'opt_11019',
      kind: 'ALTERNATIVE_SERVICE',
      title: 'Switch to 11019 · Konark Express',
      subtitle: 'Departs KYN 11:20 · Arrives PUNE 13:55 · PF 4',
      trainNumber: '11019',
      trainName: 'Konark Express',
      departure: '11:20',
      arrival: '13:55',
      platform: '4',
      transferSec: 540,
      bufferSec: availableSec + 35 * 60 - 540,
      feasibility: 'FEASIBLE',
      availability: 'UNKNOWN',
      reason: 'Safest onward buffer (+35 min later departure). Verify seat/ticket availability on IRCTC.',
    },
    {
      id: 'opt_12123',
      kind: 'ALTERNATIVE_SERVICE',
      title: 'Switch to 12123 · Deccan Queen SF',
      subtitle: 'Departs KYN 11:05 · Arrives PUNE 13:35 · PF 5',
      trainNumber: '12123',
      trainName: 'Deccan Queen SF',
      departure: '11:05',
      arrival: '13:35',
      platform: '5',
      transferSec: 420,
      bufferSec: availableSec + 20 * 60 - 420,
      feasibility: 'FEASIBLE',
      availability: 'UNKNOWN',
      reason: 'Fastest recovery arrival (+15 min vs original). Verify seat/ticket availability on IRCTC.',
    },
  ];

  const feasStyle = (f: RescueOption['feasibility']) => {
    if (f === 'FEASIBLE') return { bg: '#e6f3ec', color: '#145c46' };
    if (f === 'UNCERTAIN') return { bg: '#fff8e3', color: '#8f6212' };
    if (f === 'INFEASIBLE') return { bg: '#fceaea', color: '#a82c2c' };
    return { bg: '#eef0ec', color: '#56645d' };
  };

  const handleSwitch = (opt: RescueOption) => {
    if (!opt.trainNumber || !opt.trainName || !opt.departure || !opt.arrival || !opt.platform) return;
    switchToAlternative(opt.trainNumber, opt.trainName, opt.departure, opt.arrival, opt.platform);
    setSwitchedId(opt.id);
  };

  const handleBackendSwitch = async (option: BackendRescueOption) => {
    if (!journeyId || !activeJourney) return;
    setSwitching(true);
    setBackendError('');
    try {
      const updated = await switchJourney(journeyId, option.option_id, activeJourney.version);
      setActiveJourney(updated);
      setBackendPlan(null);
      setSwitchedId(option.option_id);
    } catch (error) {
      setBackendError(error instanceof ApiError ? error.message : 'The backend could not switch this journey.');
    } finally {
      setSwitching(false);
    }
  };

  const runPorterAction = async (action: 'create' | 'refresh' | 'verify' | 'cancel', option?: BackendRescueOption) => {
    if (!journeyId || !activeJourney) return;
    setSwitching(true);
    setBackendError('');
    try {
      let booking: PorterBooking;
      if (action === 'create' && option) booking = await createPorterBooking(journeyId, option.option_id, activeJourney.version);
      else if (porterBooking && action === 'refresh') booking = await getPorterBooking(journeyId, porterBooking.booking_id);
      else if (porterBooking && action === 'verify') booking = await verifyPorterBooking(journeyId, porterBooking.booking_id, porterOtp);
      else if (porterBooking && action === 'cancel') booking = await updatePorterBooking(journeyId, porterBooking.booking_id, 'CANCELLED');
      else return;
      setPorterBooking(booking);
      if (action === 'verify') setPorterOtp('');
    } catch (error) {
      setBackendError(error instanceof ApiError ? error.message : 'The assistance demo request failed.');
    } finally {
      setSwitching(false);
    }
  };

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <span className="fm-header__eyebrow">Rescue & Plan B · Constrained Enumeration</span>
          <h1>Save your connection — or recover cleanly</h1>
          <p>
            Comparing feasible interventions for <b>{candidate.inbound.trainNumber} → {candidate.outbound.trainNumber}</b> at <b>{candidate.connectionStation}</b>. Switching updates FogMode monitoring only — never railway reservations.
          </p>
        </div>
        <Link to="/active" className="button button--outline" style={{ minHeight: 40, fontSize: 12.5 }}>
          Back to dashboard
        </Link>
      </div>

      {switchedId && (
        <div className="fm-card" style={{ marginBottom: 18, background: '#e6f3ec', borderColor: '#b5dbc7', display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: '#0e4a38', fontSize: 13.5 }}>
            <CheckCircle2 size={18} />
            <strong>Monitoring switched to {candidate.outbound.trainNumber} {candidate.outbound.trainName} (PF {candidate.outbound.platform}).</strong>
          </div>
          <button type="button" className="button button--primary" style={{ minHeight: 38, fontSize: 12.5 }} onClick={() => navigate('/active')}>
            View updated dashboard <ArrowRight size={14} />
          </button>
        </div>
      )}

      {porterNote && (
        <div className="fm-card" style={{ marginBottom: 16, background: '#fff8e3', borderColor: '#ebd498', fontSize: 12.5, color: '#6b4d12' }}>
          {porterNote}
        </div>
      )}

      {journeyId && (
        <section className="fm-card" style={{ marginBottom: 18 }}>
          <h2 className="fm-card__title">Plan B options from AWS</h2>
          <p className="fm-card__sub">These are backend recommendations for journey {journeyId}. They do not book or reserve a train ticket.</p>
          {backendError && <p role="alert" style={{ color: '#a82c2c' }}>{backendError}</p>}
          {!backendPlan && !backendError && <p>Loading rescue options…</p>}
          {backendPlan && <div style={{ display: 'grid', gap: 10 }}>
            {(backendPlan.options as BackendRescueOption[]).map((option) => (
              <article key={option.option_id} style={{ borderTop: '1px solid var(--line)', paddingTop: 10 }}>
                <strong>{option.title}</strong>
                <div style={{ fontSize: 12.5, color: 'var(--muted)', marginTop: 4 }}>{option.summary} {option.caveat}</div>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, marginTop: 8 }}>
                  <span style={{ fontSize: 12 }}>Buffer: {option.buffer_seconds == null ? 'Unknown' : formatDuration(option.buffer_seconds)} · Ticket availability is unverified</span>
                  {option.kind === 'ALTERNATE_TRAIN' && option.feasible && activeJourney && (
                    <button type="button" className="button button--primary" disabled={switching} onClick={() => void handleBackendSwitch(option)}>
                      {switching ? 'Switching…' : 'Switch monitoring'} <ArrowRight size={14} />
                    </button>
                  )}
                  {option.kind === 'ASSISTANCE' && option.feasible && activeJourney && !porterBooking && (
                    <button type="button" className="button button--outline" disabled={switching} onClick={() => void runPorterAction('create', option as BackendRescueOption)}>{switching ? 'Requesting…' : 'Request demo assistance'}</button>
                  )}
                </div>
              </article>
            ))}
            {!backendPlan.options.length && <p>No backend rescue options are available for this journey right now.</p>}
          </div>}
          {porterBooking && <div style={{ marginTop: 14, padding: 12, borderRadius: 10, background: '#fff8e3', border: '1px solid #ebd498' }}>
            <strong>Demo assistance · {porterBooking.status}</strong>
            <p style={{ margin: '5px 0', fontSize: 12.5 }}>{porterBooking.disclaimer} Pickup: {porterBooking.pickup_landmark ?? 'Unknown'}.</p>
            {porterBooking.demo_otp && <p style={{ margin: '5px 0', fontSize: 12.5 }}>One-time demo OTP: <b>{porterBooking.demo_otp}</b></p>}
            {porterBooking.status === 'CONFIRMED' && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <input value={porterOtp} onChange={(event) => setPorterOtp(event.target.value.replace(/\D/g, '').slice(0, 6))} placeholder="6-digit OTP" inputMode="numeric" aria-label="Demo pickup OTP" />
              <button type="button" className="button button--primary" disabled={switching || porterOtp.length !== 6} onClick={() => void runPorterAction('verify')}>Verify OTP</button>
              <button type="button" className="button button--outline" disabled={switching} onClick={() => void runPorterAction('cancel')}>Cancel booking</button>
            </div>}
            <button type="button" className="button button--outline" style={{ marginTop: 8 }} disabled={switching} onClick={() => void runPorterAction('refresh')}>Refresh booking status</button>
          </div>}
        </section>
      )}

      {!journeyId && <div style={{ marginBottom: 10, color: 'var(--muted)', fontSize: 12 }}>The options below are a local preview. Track a backend journey to load real API recommendations.</div>}
      {!journeyId && <div style={{ display: 'grid', gap: 14 }}>
        {options.map((opt) => {
          const st = feasStyle(opt.feasibility);
          const Icon = opt.kind === 'NAVIGATION' ? Compass : opt.kind === 'PORTER' ? UserCheck : TrainFront;
          return (
            <article key={opt.id} className="fm-card" style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.5fr) minmax(200px, 0.85fr) auto', gap: 16, alignItems: 'center' }}>
              <div>
                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                  <span className="fm-pill" style={{ background: st.bg, color: st.color }}>{opt.feasibility}</span>
                  <span style={{ fontSize: 10.5, fontWeight: 700, letterSpacing: '0.06em', color: 'var(--muted)', textTransform: 'uppercase' }}>{opt.kind.replace('_', ' ')}</span>
                  {opt.kind === 'ALTERNATIVE_SERVICE' && <span className="fm-pill fm-pill--timetable">Ticket: Check IRCTC</span>}
                </div>
                <h3 className="fm-card__title" style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 16 }}>
                  <Icon size={16} color="#145746" /> {opt.title}
                </h3>
                <p className="fm-card__sub" style={{ marginTop: 2 }}>{opt.subtitle}</p>
                <p style={{ margin: '7px 0 0', fontSize: 12, color: '#4c5c55', lineHeight: 1.45 }}>{opt.reason}</p>
              </div>

              <div style={{ padding: '10px 14px', borderRadius: 10, background: '#f5f6f1', border: '1px solid var(--line)', display: 'grid', gap: 4 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                  <span style={{ color: 'var(--muted)' }}>Required</span>
                  <strong>{formatDuration(opt.transferSec)}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                  <span style={{ color: 'var(--muted)' }}>Buffer</span>
                  <strong style={{ color: opt.bufferSec >= 120 ? '#145c46' : opt.bufferSec >= 0 ? '#8f6212' : '#a82c2c' }}>
                    {formatDuration(opt.bufferSec)}
                  </strong>
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                {opt.kind === 'NAVIGATION' && (
                  <Link to="/stations" className="button button--outline" style={{ minHeight: 40, fontSize: 12.5 }}>
                    Open 3D Route
                  </Link>
                )}
                {opt.kind === 'PORTER' && (
                  <button type="button" className="button button--outline" style={{ minHeight: 40, fontSize: 12.5 }} onClick={() => setPorterNote('Prototype notice: Porter booking is simulated only and requires a confirmed local operator before real-world use.')}>
                    <ShieldAlert size={14} /> Preview flow
                  </button>
                )}
                {opt.kind === 'ALTERNATIVE_SERVICE' && (
                  <button type="button" className="button button--primary" style={{ minHeight: 40, fontSize: 12.5 }} onClick={() => handleSwitch(opt)}>
                    Switch monitoring <ArrowRight size={14} />
                  </button>
                )}
              </div>
            </article>
          );
        })}
      </div>}

      <style>{`@media (max-width: 900px) { .fm-page article.fm-card { grid-template-columns: 1fr !important; } }`}</style>
    </div>
  );
}
