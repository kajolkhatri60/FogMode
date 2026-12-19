import { FormEvent, useState } from 'react';
import { ArrowRight, CalendarDays, Clock3, MapPin, Search, ShieldCheck, SlidersHorizontal, TrainFront } from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';
import { JourneyCandidate, addMinutesHHMM, classifyRisk, formatDuration } from '../data/fogmodeData';
import { mapSearchCandidate, useJourney } from '../context/JourneyContext';
import { searchJourneys, searchTrains, ApiError } from '../api/client';

export function PlanJourneyPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { profile, searchResults, setSearchResults, selectSearchCandidate, createTrackedJourney } = useJourney();
  const [from, setFrom] = useState(() => (location.state as { from?: string } | null)?.from || 'AAA');
  const [to, setTo] = useState(() => (location.state as { to?: string } | null)?.to || 'BBB');
  const [interchange, setInterchange] = useState('KYN');
  const [date, setDate] = useState(() => (location.state as { date?: string } | null)?.date || '2026-12-17');
  const [filterMode, setFilterMode] = useState<'all' | 'safe' | 'accessible'>('all');
  const [searchNotice, setSearchNotice] = useState('');
  const [searchError, setSearchError] = useState('');
  const [searching, setSearching] = useState(false);
  const [trainItems, setTrainItems] = useState<Array<Record<string, unknown>> | null>(null);
  const [trainError, setTrainError] = useState('');
  const [searchingTrains, setSearchingTrains] = useState(false);

  const loadDemoRoute = () => {
    setFrom('AAA');
    setTo('BBB');
    setInterchange('KYN');
    setDate('2026-12-17');
    setSearchResults([]);
    setSearchNotice('Verified synthetic demo loaded. Select Find connections to query AWS.');
    setSearchError('');
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSearching(true);
    setSearchError('');
    setSearchNotice('');
    try {
      const result = await searchJourneys({
        from, to, date,
        profile: {
          mobility: profile.mobility,
          luggage: profile.luggage,
          station_familiarity: profile.stationFamiliarity,
          party_size: profile.partySize,
          avoid_stairs: profile.avoidStairs,
        },
      });
      setSearchResults(result.items);
      setSearchNotice(result.disclaimer ?? `${result.items.length} backend connections returned. Data mode: ${result.data_mode}.`);
    } catch (error) {
      setSearchResults([]);
      setSearchError(error instanceof ApiError ? error.message : 'Could not reach the FogMode API. Check the API URL and your connection.');
    } finally {
      setSearching(false);
    }
  };

  const handleTrainSearch = async () => {
    setSearchingTrains(true);
    setTrainError('');
    try {
      const result = await searchTrains({ from, to, date });
      setTrainItems(result.items);
      if (result.disclaimer) setTrainError(result.disclaimer);
    } catch (error) {
      setTrainItems([]);
      setTrainError(error instanceof ApiError ? error.message : 'Could not search trains through AWS.');
    } finally {
      setSearchingTrains(false);
    }
  };

  const [creating, setCreating] = useState(false);
  const selectCandidate = async (cand: JourneyCandidate, goSetup: boolean) => {
    const selected = searchResults.find((item) => `${item.legs[0].train_number}-${item.legs[1].train_number}-${item.legs[0].origin_start_date}` === cand.id);
    if (selected) selectSearchCandidate(selected);
    if (goSetup) {
      navigate('/setup');
      return;
    }
    setCreating(true);
    setSearchError('');
    try {
      await createTrackedJourney(selected);
      navigate('/active');
    } catch (error) {
      setSearchError(error instanceof Error ? error.message : 'Could not start journey monitoring.');
    } finally {
      setCreating(false);
    }
  };

  const visible = searchResults.map(mapSearchCandidate).filter((c) => {
    if (filterMode === 'all') return true;
    const [ih, im] = c.inbound.expectedArrival.split(':').map(Number);
    const [oh, om] = c.outbound.expectedDeparture.split(':').map(Number);
    const avail = (oh * 60 + om - (ih * 60 + im)) * 60;
    const buf = avail - (profile.avoidStairs ? c.accessibleTransferSec : c.guidedTransferSec);
    if (filterMode === 'safe') return buf > 300;
    return c.tags.some((t) => t.toLowerCase().includes('step') || t.toLowerCase().includes('same island'));
  });

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <span className="fm-header__eyebrow">Smart Journey Search · Time-Dependent Join</span>
          <h1>Find safer two-train connections</h1>
          <p>
            Compare inbound delay risk, platform transfer buffers at Kalyan Junction, and onward arrival before you commit to a connection.
          </p>
        </div>
        <span className="fm-pill fm-pill--replay"><span className="fm-dot" /> BACKEND · Replay timetable</span>
      </div>

      {/* IRCTC / RailRadar inspired search bar */}
      <form className="fm-card" onSubmit={handleSubmit} style={{ marginBottom: 20 }}>
        <div className="journey-search__form">
          <label className="search-field">
            <span>From</span>
            <div><MapPin size={16} /><input value={from} onChange={(e) => setFrom(e.target.value.toUpperCase())} placeholder="Station code (e.g. AAA)" required /></div>
          </label>
          <span className="search-field__swap" aria-hidden="true"><ArrowRight size={16} /></span>
          <label className="search-field">
            <span>To</span>
            <div><MapPin size={16} /><input value={to} onChange={(e) => setTo(e.target.value.toUpperCase())} placeholder="Station code (e.g. BBB)" required /></div>
          </label>
          <label className="search-field search-field--interchange">
            <span>Interchange Hub</span>
            <div>
              <select value={interchange} onChange={(e) => setInterchange(e.target.value)}>
                <option value="KYN">Kalyan Jn (KYN) — 3D Ready</option>
                <option value="CNB">Kanpur Central (CNB)</option>
                <option value="BCT">Mumbai Central (BCT)</option>
              </select>
            </div>
          </label>
          <label className="search-field search-field--date">
            <span>Travel Date</span>
            <div><CalendarDays size={16} /><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></div>
          </label>
          <button type="submit" className="button button--primary journey-search__submit" disabled={searching}>
            <Search size={15} /> {searching ? 'Searching…' : 'Find connections'}
          </button>
        </div>
        {searchNotice && <p className="journey-search__message" role="status">{searchNotice}</p>}
        {searchError && <p className="journey-search__message" role="alert">{searchError}</p>}
        <button type="button" className="button button--outline" style={{ minHeight: 34, marginTop: 10, fontSize: 11.5 }} onClick={loadDemoRoute}>
          Load verified demo route (AAA → BBB)
        </button>
        <button type="button" className="button button--outline" style={{ minHeight: 34, marginTop: 10, marginLeft: 8, fontSize: 11.5 }} disabled={searchingTrains} onClick={() => void handleTrainSearch()}>
          {searchingTrains ? 'Searching trains…' : 'Search individual trains'}
        </button>
      </form>

      {trainItems && <section className="fm-card" style={{ marginBottom: 18 }}>
        <h2 className="fm-card__title">Individual train search · Replay</h2>
        {trainError && <p style={{ fontSize: 12.5 }}>{trainError}</p>}
        {trainItems.length === 0 ? <p>No train legs matched these station codes and date.</p> : <div style={{ display: 'grid', gap: 8, marginTop: 10 }}>
          {trainItems.map((item, index) => <div key={`${String(item.train_number)}-${index}`} style={{ borderTop: '1px solid var(--line)', paddingTop: 8, fontSize: 12.5 }}>
            <b>Train {String(item.train_number)}</b> · {String(item.from_station)} → {String(item.to_station)} · {String(item.scheduled_departure)} – {String(item.scheduled_arrival)}
          </div>)}
        </div>}
      </section>}

      {/* Filter pills */}
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 14 }}>
        <div className="fm-tabs" role="tablist" aria-label="Filter candidates">
          {([
            ['all', `All routes (${searchResults.length})`],
            ['safe', 'Safest buffer'],
            ['accessible', 'Same island / step-free'],
          ] as const).map(([key, label]) => (
            <button key={key} type="button" role="tab" aria-selected={filterMode === key} className={`fm-tab${filterMode === key ? ' fm-tab--active' : ''}`} onClick={() => setFilterMode(key)}>
              {label}
            </button>
          ))}
        </div>
        <button type="button" className="button button--outline" style={{ minHeight: 38, fontSize: 12.5 }} onClick={() => navigate('/setup')}>
          <SlidersHorizontal size={14} /> Edit passenger profile
        </button>
      </div>

      {/* Ranked connection cards */}
      <div style={{ display: 'grid', gap: 15 }}>
        {!searching && searchResults.length === 0 && (
          <div className="fm-card" role="status">Enter station codes and a date, then select <b>Find connections</b>. The verified AWS demo uses AAA → KYN → BBB on 17 Dec 2026 and is synthetic replay data.</div>
        )}
        {visible.map((cand) => {
          const backendItem = searchResults.find((item) => `${item.legs[0].train_number}-${item.legs[1].train_number}-${item.legs[0].origin_start_date}` === cand.id);
          const backendAssessment = backendItem?.assessment;
          const [ih, im] = cand.inbound.expectedArrival.split(':').map(Number);
          const [oh, om] = cand.outbound.expectedDeparture.split(':').map(Number);
          const availableSec = (oh * 60 + om - (ih * 60 + im)) * 60;
          const reqSec = profile.avoidStairs ? cand.accessibleTransferSec : cand.guidedTransferSec;
          const bufSec = availableSec - reqSec;
          const risk = classifyRisk(bufSec);
          const latestArr = addMinutesHHMM(cand.outbound.expectedDeparture, -Math.round(reqSec / 60));

          return (
            <article key={cand.id} className="fm-card" style={{ display: 'grid', gap: 14 }}>
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
                  <span className="fm-pill" style={{ background: risk.bg, color: risk.color }}>
                    <span className="fm-dot" /> {backendAssessment?.risk_level ?? 'UNKNOWN'}
                  </span>
                  <span className={`fm-pill ${cand.dataMode === 'REPLAY' ? 'fm-pill--replay' : 'fm-pill--timetable'}`}>
                    {cand.dataMode}
                  </span>
                  {cand.tags.map((t) => (
                    <span key={t} style={{ fontSize: 11, fontWeight: 600, color: '#4c5c55', padding: '3px 9px', borderRadius: 999, background: '#f0f2ec' }}>
                      {t}
                    </span>
                  ))}
                </div>
                <span style={{ fontSize: 11.5, color: 'var(--muted)' }}>
                  Ticket availability: <strong style={{ color: '#2b3c35' }}>Verify on IRCTC</strong>
                </span>
              </div>

              {/* Two-leg horizontal train timeline */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 14, alignItems: 'center' }}>
                <div style={{ padding: '12px 14px', borderRadius: 11, background: '#f6f7f2', border: '1px solid var(--line)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 12, marginBottom: 4 }}>
                    <strong style={{ color: '#145746' }}><TrainFront size={13} style={{ display: 'inline', verticalAlign: -2, marginRight: 5 }} />{cand.inbound.trainNumber} · {cand.inbound.trainName}</strong>
                    <span style={{ fontSize: 10.5, fontWeight: 700, color: cand.inbound.delayMinutes > 15 ? '#b44816' : '#145c46' }}>
                      {cand.inbound.delayMinutes > 0 ? `+${cand.inbound.delayMinutes}m` : 'On time'}
                    </span>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13.5, fontWeight: 800, fontVariantNumeric: 'tabular-nums' }}>
                    <span>{cand.inbound.fromStation} {cand.inbound.expectedDeparture}</span>
                    <span style={{ color: '#94a09a' }}>→</span>
                    <span>{cand.connectionStation} {cand.inbound.expectedArrival}</span>
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--muted)', marginTop: 3 }}>
                    Sched {cand.inbound.scheduledArrival} · Est. PF <b>{cand.inbound.platform}</b> · Coach <b>{cand.inbound.coach}</b>
                  </div>
                </div>

                <div style={{ textAlign: 'center', padding: '10px 12px', borderRadius: 11, border: '1px dashed #c8d2cb', background: '#fffefa' }}>
                  <div style={{ fontSize: 10.5, fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--muted)' }}>
                    Transfer at {cand.connectionStation}
                  </div>
                  <div style={{ fontSize: 20, fontWeight: 800, color: risk.color, marginTop: 2, fontVariantNumeric: 'tabular-nums' }}>
                    {backendAssessment?.buffer_seconds == null ? 'Unknown' : formatDuration(backendAssessment.buffer_seconds)} buffer
                  </div>
                  <div style={{ fontSize: 11, color: '#55645d', marginTop: 2 }}>
                    {backendAssessment?.available_seconds == null ? 'Available window unknown' : `${formatDuration(backendAssessment.available_seconds)} window`} · Transfer {backendAssessment?.transfer.estimate_seconds == null ? 'unknown' : formatDuration(backendAssessment.transfer.estimate_seconds)} · Latest arr {backendAssessment?.latest_feasible_arrival ?? latestArr}
                  </div>
                </div>

                <div style={{ padding: '12px 14px', borderRadius: 11, background: '#f2f5f9', border: '1px solid #d7e0ea' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 12, marginBottom: 4 }}>
                    <strong style={{ color: '#224472' }}><TrainFront size={13} style={{ display: 'inline', verticalAlign: -2, marginRight: 5 }} />{cand.outbound.trainNumber} · {cand.outbound.trainName}</strong>
                    <span style={{ fontSize: 10.5, fontWeight: 700, color: '#224472' }}>{cand.outbound.status}</span>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13.5, fontWeight: 800, fontVariantNumeric: 'tabular-nums' }}>
                    <span>{cand.connectionStation} {cand.outbound.expectedDeparture}</span>
                    <span style={{ color: '#94a09a' }}>→</span>
                    <span>{cand.outbound.toStation} {cand.outbound.expectedArrival}</span>
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--muted)', marginTop: 3 }}>
                    Est. PF <b>{cand.outbound.platform}</b> · Coach <b>{cand.outbound.coach}</b> · Arrives {cand.destinationArrival}
                  </div>
                </div>
              </div>

              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 10, paddingTop: 4, borderTop: '1px solid #eff1ec' }}>
                <span style={{ fontSize: 11.5, color: 'var(--muted)', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <Clock3 size={13} /> Provenance: {cand.inbound.provenance} inbound · {cand.outbound.provenance} outbound
                </span>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  <button type="button" className="button button--outline" style={{ minHeight: 38, fontSize: 12.5 }} onClick={() => selectCandidate(cand, true)}>
                    Customize profile
                  </button>
                  <button type="button" className="button button--primary" style={{ minHeight: 38, fontSize: 12.5 }} disabled={creating} onClick={() => void selectCandidate(cand, false)}>
                    <ShieldCheck size={14} /> {creating ? 'Starting…' : 'Track connection'} <ArrowRight size={14} />
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
