import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import {
  ArrowLeft, ArrowRight, CalendarDays, ChevronRight,
  Footprints, Info, Route, ShieldCheck, TrainFront,
} from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';

import {
  searchBookedJourney,
  searchJourneys,
  searchTrains,
} from '../api/client';

import type {
  JourneyLeg,
  JourneySearchCandidate,
  JourneySearchResponse,
  TrainSearchResponse,
} from '../api/types';

import { GuidedDemoButton } from '../components/home/GuidedDemoButton';
import { StationField } from '../components/home/StationField';
import { useJourney } from '../context/JourneyContext';
import { formatIst, formatSeconds, todayIst, tomorrowIst } from '../utils/format';
import { loadStations, resolveStation } from '../utils/stations';
import { PassengerPreferences } from '../components/PassengerPreferences';
import './planJourney.css';

type Kind = 'connections' | 'direct';
type Screen = 'choose' | 'results' | 'booked';

type SearchResult =
  | { kind: 'connections'; response: JourneySearchResponse }
  | { kind: 'direct'; response: TrainSearchResponse };

type Names = Record<string, string>;

function stationName(names: Names, code: string) {
  const name = names[code] || code;
  return name.toLowerCase().replace(
    /\b[a-z]/g,
    letter => letter.toUpperCase(),
  );
}

function clock(value: string) {
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(new Date(value));
}

function travelDate(value: string) {
  if (!value) return 'Select date';
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata',
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(new Date(`${value}T12:00:00+05:30`));
}

function duration(start: string, end: string) {
  const minutes = Math.max(
    0,
    Math.round((Date.parse(end) - Date.parse(start)) / 60000),
  );
  const hours = Math.floor(minutes / 60);
  return `${hours ? `${hours}h ` : ''}${minutes % 60}m`;
}

function legKey(leg: JourneyLeg) {
  return [
    leg.train_number, leg.origin_start_date,
    leg.from_stop_sequence, leg.to_stop_sequence,
  ].join(':');
}

function LegTimeline({
  leg, names,
}: {
  leg: JourneyLeg;
  names: Names;
}) {
  return (
    <div className="pj-leg">
      <div className="pj-leg-title">
        <TrainFront size={17} />
        <strong>Train {leg.train_number}</strong>
        <small>{duration(leg.scheduled_departure, leg.scheduled_arrival)}</small>
      </div>

      <div className="pj-stop">
        <div className="pj-stop-time">
          <strong>{clock(leg.scheduled_departure)}</strong>
          <small>{formatIst(leg.scheduled_departure)}</small>
        </div>
        <div>
          <strong>{stationName(names, leg.from_station)}</strong>
          <small>{leg.from_station} · Departure</small>
        </div>
      </div>

      <div className="pj-stop">
        <div className="pj-stop-time">
          <strong>{clock(leg.scheduled_arrival)}</strong>
          <small>{formatIst(leg.scheduled_arrival)}</small>
        </div>
        <div>
          <strong>{stationName(names, leg.to_station)}</strong>
          <small>{leg.to_station} · Arrival</small>
        </div>
      </div>
    </div>
  );
}

function ConnectionCard({
  item, names, onSelect,
}: {
  item: JourneySearchCandidate;
  names: Names;
  onSelect: () => void;
}) {
  const first = item.legs[0];
  const last = item.legs[1];
  const a = item.assessment;

  const { profile: recommendationProfile } = useJourney();

  const available = a.available_seconds;
  const minimum = a.transfer.min_seconds;
  const maximum = a.transfer.max_seconds;

  const needsStepFree =
    recommendationProfile.avoidStairs
    || recommendationProfile.mobility === 'WHEELCHAIR';

  let scheduledLabel = 'Transfer unverified';
  let scheduledColor = 'unknown';

  if (
    available != null
    && minimum != null
    && maximum != null
  ) {
    if (available < minimum) {
      scheduledLabel = 'Likely insufficient time';
      scheduledColor = 'high_risk';
    } else if (
      needsStepFree
      || a.risk_level === 'UNKNOWN'
      || a.evidence_quality === 'INSUFFICIENT'
      || a.transfer.basis === 'UNKNOWN'
    ) {
      scheduledLabel = 'Transfer unverified';
      scheduledColor = 'unknown';
    } else if (
      available - maximum >= 600
      && a.risk_level !== 'HIGH_RISK'
      && a.risk_level !== 'LIKELY_INFEASIBLE'
    ) {
      scheduledLabel = 'Comfortable scheduled transfer';
      scheduledColor = 'normal';
    } else {
      scheduledLabel = 'Tight scheduled transfer';
      scheduledColor = 'caution';
    }
  }


  const riskLabels: Record<string, string> = {
    NORMAL: 'Feasible',
    CAUTION: 'Caution',
    HIGH_RISK: 'High risk',
    LIKELY_INFEASIBLE: 'Likely infeasible',
    UNKNOWN: 'Uncertain',
  };

  return (
    <article className="pj-card pj-result">
      <div className="pj-row">
        <span
          className={`pj-risk pj-risk-${scheduledColor}`}
          title={`Backend assessment: ${riskLabels[a.risk_level]}`}
        >
          {scheduledLabel}
        </span>
        <small>
          {duration(first.scheduled_departure, last.scheduled_arrival)}
          {' · 1 change'}
        </small>
      </div>

      <p className="pj-muted" style={{ margin: 0 }}>
          Timetable only · Live running unconfirmed
        </p>

        <div className="pj-overview">
        <div>
          <strong>{clock(first.scheduled_departure)}</strong>
          <span>{stationName(names, first.from_station)}</span>
          <small>{first.from_station}</small>
        </div>
        <div className="pj-overview-middle">
          <span className="pj-rail-line"><i /></span>
          <small>via {stationName(names, item.connection_station)}</small>
        </div>
        <div className="pj-align-right">
          <strong>{clock(last.scheduled_arrival)}</strong>
          <span>{stationName(names, last.to_station)}</span>
          <small>{last.to_station}</small>
        </div>
      </div>

      <div className="pj-train-pair">
        <TrainFront size={16} />
        <strong>Train {first.train_number}</strong>
        <ArrowRight size={15} />
        <strong>Train {last.train_number}</strong>
      </div>

      <div className="pj-transfer">
        <Footprints size={21} />
        <div>
          <strong>
            {formatSeconds(a.available_seconds)} transfer at{' '}
            {stationName(names, item.connection_station)}
          </strong>
          <small>
            Estimated total transfer time: {formatSeconds(a.transfer.estimate_seconds)}
          </small>
          <small>
            Estimated buffer: {formatSeconds(a.buffer_seconds)}
          </small>
        </div>
      </div>

      <details className="pj-timeline-details">
        <summary>View complete journey timeline</summary>
        <LegTimeline leg={first} names={names} />
        <LegTimeline leg={last} names={names} />
      </details>

      <details className="pj-explanation">
        <summary>Why this connection assessment?</summary>
        <dl className="pj-facts">
          <dt>Available time</dt>
          <dd>{formatSeconds(a.available_seconds)}</dd>
          <dt>Transfer estimate</dt>
          <dd>{formatSeconds(a.transfer.estimate_seconds)}</dd>
          <dt>Estimated buffer</dt>
          <dd>{formatSeconds(a.buffer_seconds)}</dd>
          <dt>Evidence quality</dt>
          <dd>{a.evidence_quality.toLowerCase()}</dd>
        </dl>
        <ul>
          {a.reasons.map((reason, index) => (
            <li key={`${reason.code}-${index}`}>{reason.message}</li>
          ))}
        </ul>
      </details>

      <button className="pj-primary" onClick={onSelect}>
        Select this journey <ArrowRight size={18} />
      </button>
    </article>
  );
}

function DirectCard({
  leg, names,
}: {
  leg: JourneyLeg;
  names: Names;
}) {
  return (
    <article className="pj-card pj-result">
      <div className="pj-row">
        <strong>Train {leg.train_number}</strong>
        <span className="pj-neutral">Direct</span>
      </div>

      <div className="pj-overview">
        <div>
          <strong>{clock(leg.scheduled_departure)}</strong>
          <span>{stationName(names, leg.from_station)}</span>
          <small>{leg.from_station}</small>
        </div>
        <div className="pj-overview-middle">
          <small>{duration(leg.scheduled_departure, leg.scheduled_arrival)}</small>
          <span className="pj-rail-line"><i /></span>
          <small>No change</small>
        </div>
        <div className="pj-align-right">
          <strong>{clock(leg.scheduled_arrival)}</strong>
          <span>{stationName(names, leg.to_station)}</span>
          <small>{leg.to_station}</small>
        </div>
      </div>

      <details className="pj-timeline-details">
        <summary>View journey timeline</summary>
        <LegTimeline leg={leg} names={names} />
      </details>

      <small className="pj-muted">
        No connecting train on this itinerary.
      </small>
    </article>
  );
}

export function PlanJourneyPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const { profile, setProfile, selectSearchCandidate } = useJourney();

  const incoming = location.state as {
    from?: string;
    to?: string;
    date?: string;
    autoSearch?: boolean;
    booked?: boolean;
  } | null;

  const [from, setFrom] = useState(incoming?.from || '');
  const [to, setTo] = useState(incoming?.to || '');
  const [date, setDate] = useState(() => {
    if (incoming?.booked) {
      return incoming.date || todayIst();
    }

    const minimum = tomorrowIst();

    return incoming?.date && incoming.date >= minimum
      ? incoming.date
      : minimum;
  });

  const [names, setNames] = useState<Names>({});
  const [editing, setEditing] = useState(
    !(incoming?.from && incoming?.to),
  );

  const [screen, setScreen] = useState<Screen>(
    incoming?.booked ? 'booked' : 'choose',
  );

  const [kind, setKind] = useState<Kind>('connections');
  const [departureAfter, setDepartureAfter] = useState('');
  const [directPreview, setDirectPreview] =
    useState<JourneyLeg | null>(null);
  const [result, setResult] = useState<SearchResult | null>(null);
  const [bookedResult, setBookedResult] =
    useState<JourneySearchResponse | null>(null);

  const [interchange, setInterchange] = useState('');
  const [firstTrain, setFirstTrain] = useState('');
  const [secondTrain, setSecondTrain] = useState('');
  const [secondDate, setSecondDate] = useState(
    incoming?.date || todayIst(),
  );

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const inFlight = useRef(false);

  useEffect(() => {
    let cancelled = false;

    loadStations().then(stations => {
      if (cancelled) return;
      setNames(Object.fromEntries(
        stations.map(station => [station.code, station.name]),
      ));
    }).catch(() => {
      // StationField displays catalogue-loading errors.
    });

    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    document.getElementById('plan-top')?.scrollIntoView({
      block: 'start',
    });
  }, [screen]);

  function updatePreferences(patch: Partial<typeof profile>) {
    setProfile({ ...profile, ...patch });
    setResult(null);
    setBookedResult(null);
    setDirectPreview(null);
  }

  function passengerProfile() {
    return {
      mobility: profile.mobility,
      luggage: profile.luggage,
      station_familiarity: profile.stationFamiliarity,
      party_size: profile.partySize,
      avoid_stairs: profile.avoidStairs,
    };
  }

  async function validatedStations() {
    const origin = await resolveStation(from);
    const destination = await resolveStation(to);

    if (origin === destination) {
      throw new Error('Choose different origin and destination stations.');
    }

    if (!date) {
      throw new Error('Choose a travel date.');
    }

    return { origin, destination };
  }

  async function confirmRoute(event: FormEvent) {
    event.preventDefault();
    setError('');

    try {
      const { origin, destination } = await validatedStations();
      setFrom(origin);
      setTo(destination);
      setSecondDate(date);
      setEditing(false);
      setResult(null);
      setBookedResult(null);
      setScreen('choose');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Invalid route.');
    }
  }

  async function runSearch(next: Kind) {
    if (!date || date < tomorrowIst()) {
      setError('Choose a travel date from tomorrow onwards.');
      return;
    }

    if (inFlight.current) return;

    inFlight.current = true;
    setLoading(true);
    setError('');
    setResult(null);
    setDirectPreview(null);
    setKind(next);
    setScreen('results');

    try {
      const { origin, destination } = await validatedStations();

      setFrom(origin);
      setTo(destination);

      const params = {
        from: origin,
        to: destination,
        date,
        dataMode: 'CACHED' as const,
        departureAfter: departureAfter || undefined,
      };

      if (next === 'connections') {
        const [response, direct] = await Promise.all([
          searchJourneys({
            ...params,
            profile: passengerProfile(),
          }),
          searchTrains(params).catch(() => null),
        ]);

        setResult({ kind: next, response });

        if (direct?.items.length) {
          const options = [...direct.items].sort((a, b) =>
            Date.parse(a.scheduled_arrival)
            - Date.parse(b.scheduled_arrival)
          );

          setDirectPreview(options[0]);
        }
      } else {
        const response = await searchTrains(params);
        setResult({ kind: next, response });
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Search failed.');
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }

  async function findBookedJourney(event: FormEvent) {
    event.preventDefault();

    if (inFlight.current) return;

    inFlight.current = true;
    setLoading(true);
    setError('');
    setBookedResult(null);

    try {
      const { origin, destination } = await validatedStations();
      const hub = await resolveStation(interchange);

      if (hub === origin || hub === destination) {
        throw new Error('Choose a different interchange station.');
      }

      const response = await searchBookedJourney({
        from: origin,
        to: destination,
        connectionStation: hub,
        date,
        outboundDate: secondDate,
        inboundTrain: firstTrain.trim(),
        outboundTrain: secondTrain.trim(),
        profile: passengerProfile(),
      });

      if (response.search_type !== 'BOOKED') {
        throw new Error(
          'Exact booked-train lookup requires the updated backend.',
        );
      }

      if (response.items.some(item =>
        item.legs[0].train_number !== firstTrain.trim()
        || item.legs[1].train_number !== secondTrain.trim()
        || item.legs[0].from_station !== origin
        || item.connection_station !== hub
        || item.legs[1].to_station !== destination
      )) {
        throw new Error('Returned itinerary does not match your trains.');
      }

      setBookedResult(response);
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : 'Unable to verify trains.',
      );
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }

  function select(item: JourneySearchCandidate) {
    selectSearchCandidate(item, 'TIMETABLE');
    navigate('/setup');
  }

  function goBack() {
    setError('');
    if (screen !== 'choose') {
      setScreen('choose');
      setBookedResult(null);
    } else {
      navigate('/');
    }
  }

  return (
    <main className="pj-page" id="plan-top">
      <div className="pj-titlebar">
        <button
          className="pj-back"
          onClick={goBack}
          disabled={loading}
          aria-label="Back"
        >
          <ArrowLeft size={21} />
        </button>
        <h1>
          {screen === 'booked'
            ? 'Protect a booked journey'
            : screen === 'results'
              ? 'Search results'
              : 'Plan journey'}
        </h1>
      </div>

      {editing && (
        <p className="fog-coverage-notice">
          <strong>Available timetable coverage</strong>
          Search stations from our supported dataset.
          To explore a tested journey, try Kalyan Junction (KYN)
          to Pune Junction (PUNE).
          Individual train services and operating dates may vary.
        </p>
)}

      {editing ? (
        <form className="pj-card pj-form" onSubmit={confirmRoute}>
          <StationField label="From" value={from} onChange={setFrom} />
          <StationField label="To" value={to} onChange={setTo} />
          <label className="pj-field">
            Travel date
            <input
              type="date"
              min={screen === 'booked' ? undefined : tomorrowIst()}
              value={date}
              required
              onChange={event => setDate(event.target.value)}
            />
          </label>
          <button className="pj-primary" type="submit">
            Continue <ArrowRight size={18} />
          </button>
        </form>
      ) : (
        <section className="pj-card pj-route-summary">
          <div className="pj-route">
            <div>
              <small>From</small>
              <strong>{stationName(names, from)}</strong>
              <small>{from}</small>
            </div>
            <ArrowRight size={20} />
            <div className="pj-align-right">
              <small>To</small>
              <strong>{stationName(names, to)}</strong>
              <small>{to}</small>
            </div>
          </div>

          <div className="pj-route-footer">
            <span><CalendarDays size={17} /> {travelDate(date)}</span>
            <button
              className="pj-link"
              disabled={loading}
              onClick={() => {
                setEditing(true);
                setScreen('choose');
                setError('');
              }}
            >
              Edit
            </button>
          </div>
        </section>
      )}

      {!editing && (
        <section className="pj-card pj-preferences">

          {screen !== 'booked' && (
            <label className="pj-field">
              Depart after (optional)
              <input
                type="time"
                value={departureAfter}
                disabled={loading}
                onChange={event => {
                  setDepartureAfter(event.target.value);
                  setResult(null);
                  setDirectPreview(null);
                }}
              />
              <small>
                Leave empty to search throughout the day.
                Times are in IST.
              </small>
            </label>
          )}

          <details className="pj-profile-details" open={screen === 'choose' || screen === 'booked'}>
            <summary>Your travel preferences</summary>

            <p className="pj-muted">
              {profile.mobility === 'STANDARD'
                ? 'Standard mobility'
                : profile.mobility === 'SLOW_WALKING'
                  ? 'Reduced mobility'
                  : 'Wheelchair'}
              {' · '}
              {profile.luggage.toLowerCase()} luggage
              {' · '}
              {profile.partySize} passenger(s)
            </p>

            <PassengerPreferences
              profile={profile}
              onChange={updatePreferences}
              disabled={loading}
            />
          </details>

          {screen === 'results' && (
            <button
              type="button"
              className="pj-primary"
              disabled={loading}
              onClick={() => void runSearch(kind)}
            >
              Apply preferences and search
            </button>
          )}
        </section>
      )}

      {!editing && screen === 'choose' && (
        <>
          <h2 className="pj-section-title">Find your journey</h2>

          <button className="pj-choice" onClick={() => void runSearch('direct')}>
            <TrainFront size={25} />
            <span>
              <strong>Direct trains</strong>
              <small>Prefer a direct journey when available.</small>
            </span>
            <ChevronRight size={19} />
          </button>

          <button className="pj-choice" onClick={() => void runSearch('connections')}>
            <Route size={25} />
            <span>
              <strong>Connecting trains</strong>
              <small>Compare journeys with one interchange.</small>
            </span>
            <ChevronRight size={19} />
          </button>

          <button
            className="pj-booked-choice"
            onClick={() => {
              setScreen('booked');
              setSecondDate(date);
              setError('');
            }}
          >
            <ShieldCheck size={25} />
            <span>
              <strong>Already booked your trains?</strong>
              <small>Enter both trains to monitor your connection.</small>
              <span className="pj-booked-action">
                Protect my journey <ArrowRight size={17} />
              </span>
            </span>
          </button>

          <div className="pj-demo">
            <GuidedDemoButton />
          </div>
        </>
      )}

      {!editing && screen === 'results' && (
        <>
          <div className="pj-tabs" aria-label="Journey type">
            <button
              aria-pressed={kind === 'connections'}
              disabled={loading}
              onClick={() => void runSearch('connections')}
            >
              Connecting trains
            </button>
            <button
              aria-pressed={kind === 'direct'}
              disabled={loading}
              onClick={() => void runSearch('direct')}
            >
              Direct trains
            </button>
          </div>

          {loading && (
            <div className="pj-loading" role="status">
              <span className="pj-skeleton" />
              <span className="pj-skeleton" />
              <p>Checking railway services and transfer options…</p>
            </div>
          )}

          {result && (
            <>
              <div className="pj-row">
                <span className="pj-muted" role="status">
                  {result.response.items.length} timetable results
                </span>
                <span className="pj-neutral">Scheduled</span>
              </div>

              {result.response.items.length === 0 && (
                <section className="pj-card pj-empty">
                  <TrainFront size={30} />
                  <h2>No matching trains</h2>
                  <p>
                    We couldn't find a matching itinerary in our available
                    timetable. Other railway services may exist.
                  </p>
                  <button
                    className="pj-primary"
                    onClick={() => void runSearch(
                      kind === 'direct' ? 'connections' : 'direct',
                    )}
                  >
                    {kind === 'direct'
                      ? 'Check connecting trains'
                      : 'Check direct trains'}
                  </button>
                  <button
                    className="pj-link"
                    onClick={() => {
                      setEditing(true);
                      setScreen('choose');
                    }}
                  >
                    Modify search
                  </button>
                </section>
              )}

              {result.kind === 'connections' && directPreview && (
                <section className="pj-card pj-direct-advice">
                  <div className="pj-row">
                    <strong>Direct option available</strong>
                    <TrainFront size={20} />
                  </div>
                  <h2>
                    {clock(directPreview.scheduled_departure)}
                    {' → '}
                    {clock(directPreview.scheduled_arrival)}
                  </h2>
                  <p>
                    Train {directPreview.train_number} · No interchange
                  </p>
                  <small>
                    Consider avoiding a connection if you have not
                    booked your trains. Service operation is unverified.
                  </small>
                  <button
                    className="pj-primary"
                    onClick={() => void runSearch('direct')}
                  >
                    Compare direct trains <ArrowRight size={17} />
                  </button>
                </section>
              )}

              {result.kind === 'connections'
                ? result.response.items.map(item => (
                    <ConnectionCard
                      key={item.legs.map(legKey).join('|')}
                      item={item}
                      names={names}
                      onSelect={() => select(item)}
                    />
                  ))
                : result.response.items.map(leg => (
                    <DirectCard
                      key={legKey(leg)}
                      leg={leg}
                      names={names}
                    />
                  ))
              }

              <p className="pj-notice">
                <Info size={16} />
                Scheduled timetable information. Live running,
                operating dates, platforms and ticket availability
                are not confirmed.
              </p>
            </>
          )}
        </>
      )}

      {screen === 'booked' && (
        <>
          <p className="pj-intro">
            Enter both trains exactly as shown on your booked tickets.
            We will verify their timetable and assess your connection.
          </p>

          <form className="pj-card pj-form" onSubmit={findBookedJourney}>
            <h2>Train 1 — Inbound</h2>

            <StationField
              label="Boarding station"
              value={from}
              onChange={setFrom}
              disabled={loading}
            />

            <label className="pj-field">
              First train number
              <input
                value={firstTrain}
                inputMode="numeric"
                pattern="[0-9]{1,10}"
                placeholder="Enter train number"
                required
                maxLength={10}
                disabled={loading}
                onChange={event => setFirstTrain(event.target.value)}
              />
            </label>

            <label className="pj-field">
              First train boarding date
              <input
                type="date"
                value={date}
                required
                disabled={loading}
                onChange={event => setDate(event.target.value)}
              />
            </label>

            <div className="pj-form-divider">
              <Footprints size={20} />
              <span>Change trains at</span>
            </div>

            <StationField
              label="Interchange station"
              value={interchange}
              onChange={setInterchange}
              disabled={loading}
            />

            <h2>Train 2 — Connecting</h2>

            <label className="pj-field">
              Second train number
              <input
                value={secondTrain}
                inputMode="numeric"
                pattern="[0-9]{1,10}"
                placeholder="Enter train number"
                required
                maxLength={10}
                disabled={loading}
                onChange={event => setSecondTrain(event.target.value)}
              />
            </label>

            <label className="pj-field">
              Second train boarding date
              <input
                type="date"
                value={secondDate}
                min={date}
                required
                disabled={loading}
                onChange={event => setSecondDate(event.target.value)}
              />
            </label>

            <StationField
              label="Final destination"
              value={to}
              onChange={setTo}
              disabled={loading}
            />

            <button className="pj-primary" type="submit" disabled={loading}>
              {loading ? 'Verifying trains…' : 'Verify my connection'}
              <ArrowRight size={18} />
            </button>
          </form>

          {bookedResult && (
            <>
              <h2 className="pj-section-title">Your matched itinerary</h2>

              {bookedResult.items.length === 0 && (
                <div className="pj-card pj-empty">
                  <h2>No exact match</h2>
                  <p>
                    Check the train numbers, boarding dates and station
                    choices against your tickets. The service may also
                    be missing from our timetable.
                  </p>
                </div>
              )}

              {bookedResult.items.map(item => (
                <ConnectionCard
                  key={item.legs.map(legKey).join('|')}
                  item={item}
                  names={names}
                  onSelect={() => select(item)}
                />
              ))}
            </>
          )}
        </>
      )}

      {error && (
        <div className="pj-error" role="alert">
          <strong>Unable to complete the request</strong>
          <p>{error}</p>
          {screen === 'results' && (
            <button className="pj-link" onClick={() => void runSearch(kind)}>
              Retry search
            </button>
          )}
        </div>
      )}
    </main>
  );
}
