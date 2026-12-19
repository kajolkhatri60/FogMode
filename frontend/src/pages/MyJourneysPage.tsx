import { useEffect, useState } from 'react';
import { ArrowRight, CalendarDays, CheckCircle2, Clock3, ShieldAlert, TrainFront } from 'lucide-react';
import { Link } from 'react-router-dom';
import { classifyRisk, formatDuration } from '../data/fogmodeData';
import { useJourney } from '../context/JourneyContext';
import { ApiError, getJourney } from '../api/client';

export function MyJourneysPage() {
  const { candidate, inboundDelayMin, bufferSec, savedJourneys, activeJourney, setActiveJourney, journeyId } = useJourney();
  const [journeyError, setJourneyError] = useState('');
  useEffect(() => {
    if (!journeyId || activeJourney) return;
    getJourney(journeyId).then(setActiveJourney).catch((error: unknown) => {
      setJourneyError(error instanceof ApiError ? error.message : 'Could not load your saved journey from AWS.');
    });
  }, [journeyId, activeJourney]);
  const activeRisk = classifyRisk(bufferSec);

  const upcoming = savedJourneys.filter((j) => j.status === 'UPCOMING');
  const completed = savedJourneys.filter((j) => j.status === 'COMPLETED');

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <span className="fm-header__eyebrow">Saved Itineraries · Active & History</span>
          <h1>My journeys</h1>
          <p>Monitor your active two-leg trip, prepare upcoming departures, or review transfer timing lessons from past journeys.</p>
        </div>
        <Link to="/plan" className="button button--primary" style={{ minHeight: 42 }}>
          Plan new journey <ArrowRight size={15} />
        </Link>
      </div>

      {/* Highlighted Active Journey */}
      {journeyError && <p role="alert" className="fm-card" style={{ color: '#a82c2c' }}>{journeyError}</p>}
      {activeJourney ? (
        <section className="fm-card fm-card--dark" style={{ marginBottom: 24 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
            <span className="fm-pill">{activeJourney.status} · AWS {activeJourney.data_mode}</span>
            <span className="fm-pill">Backend risk: {activeJourney.assessment.risk_level}</span>
          </div>
          <h2 style={{ margin: '14px 0 6px', fontSize: 23 }}>{activeJourney.legs[0].from_station} → {activeJourney.connection_station} → {activeJourney.legs[1].to_station}</h2>
          <p className="fm-card__sub">Train {activeJourney.legs[0].train_number} → Train {activeJourney.legs[1].train_number} · Buffer {activeJourney.assessment.buffer_seconds == null ? 'Unknown' : formatDuration(activeJourney.assessment.buffer_seconds)}</p>
          <div style={{ display: 'flex', gap: 9, marginTop: 12 }}>
            <Link to="/active" className="button" style={{ background: '#d4b472', color: '#0a2f25', minHeight: 40 }}>Open AWS dashboard <ArrowRight size={14} /></Link>
          </div>
        </section>
      ) : <section className="fm-card fm-card--dark" style={{ marginBottom: 24 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span className="fm-pill" style={{ background: 'rgba(120,227,168,0.18)', color: '#9cf0be' }}>
              <span className="fm-dot fm-dot--pulse" /> ACTIVE · Today
            </span>
            <span className="fm-pill" style={{ background: 'rgba(255,255,255,0.1)', color: '#f3e3b8' }}>REPLAY DEMO</span>
          </div>
          <span className="fm-pill" style={{ background: activeRisk.bg, color: activeRisk.color }}>
            {activeRisk.label} · {formatDuration(bufferSec)} buffer
          </span>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between', gap: 16 }}>
          <div>
            <h2 style={{ margin: '0 0 6px', fontSize: 23, fontWeight: 800, letterSpacing: '-0.02em' }}>
              {candidate.inbound.fromName} → {candidate.connectionStation} → {candidate.outbound.toName}
            </h2>
            <p className="fm-card__sub">
              {candidate.inbound.trainNumber} {candidate.inbound.trainName} (+{inboundDelayMin}m) connecting to {candidate.outbound.trainNumber} {candidate.outbound.trainName}
            </p>
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 9 }}>
            <Link to="/stations" className="button" style={{ background: 'rgba(255,255,255,0.12)', color: '#fff', minHeight: 40, fontSize: 12.5 }}>
              Open 3D Map
            </Link>
            <Link to="/active" className="button" style={{ background: '#d4b472', color: '#0a2f25', minHeight: 40, fontSize: 12.5 }}>
              Open Dashboard <ArrowRight size={14} />
            </Link>
          </div>
        </div>
      </section>}

      <div className="fm-grid-2">
        <div>
          <h2 style={{ fontSize: 16, fontWeight: 700, margin: '0 0 12px', display: 'flex', alignItems: 'center', gap: 8 }}>
            <Clock3 size={16} color="#145746" /> Upcoming ({upcoming.length})
          </h2>
          <div style={{ display: 'grid', gap: 12 }}>
            {upcoming.map((j) => (
              <article key={j.id} className="fm-card">
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, marginBottom: 8 }}>
                  <span style={{ fontSize: 11.5, fontWeight: 700, color: 'var(--green)', display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                    <CalendarDays size={13} /> {j.dateLabel}
                  </span>
                  <span className="fm-pill fm-pill--risk-normal">{j.bufferMin}m buffer</span>
                </div>
                <strong style={{ display: 'block', fontSize: 15 }}>{j.fromLabel} → {j.toLabel}</strong>
                <div style={{ fontSize: 12.5, color: '#3e4e47', marginTop: 4 }}>
                  <TrainFront size={13} style={{ display: 'inline', verticalAlign: -2, marginRight: 5 }} />
                  {j.inboundTrain} → via <b>{j.connectionStation}</b> → {j.outboundTrain}
                </div>
                <p style={{ margin: '9px 0 0', fontSize: 12, color: 'var(--muted)' }}>{j.note}</p>
              </article>
            ))}
          </div>
        </div>

        <div>
          <h2 style={{ fontSize: 16, fontWeight: 700, margin: '0 0 12px', display: 'flex', alignItems: 'center', gap: 8 }}>
            <CheckCircle2 size={16} color="#145746" /> Completed ({completed.length})
          </h2>
          <div style={{ display: 'grid', gap: 12 }}>
            {completed.map((j) => (
              <article key={j.id} className="fm-card">
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, marginBottom: 8 }}>
                  <span style={{ fontSize: 11.5, fontWeight: 700, color: 'var(--muted)' }}>{j.dateLabel}</span>
                  <span className={`fm-pill ${j.risk === 'HIGH_RISK' ? 'fm-pill--risk-high' : 'fm-pill--risk-normal'}`}>
                    {j.risk === 'HIGH_RISK' ? <ShieldAlert size={11} /> : <CheckCircle2 size={11} />}
                    {j.risk === 'HIGH_RISK' ? 'Plan B used' : 'Completed'}
                  </span>
                </div>
                <strong style={{ display: 'block', fontSize: 15 }}>{j.fromLabel} → {j.toLabel}</strong>
                <div style={{ fontSize: 12.5, color: '#3e4e47', marginTop: 4 }}>
                  {j.inboundTrain} (+{j.inboundDelayMin}m) → {j.outboundTrain}
                </div>
                <p style={{ margin: '9px 0 0', fontSize: 12, color: 'var(--muted)' }}>{j.note}</p>
              </article>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
