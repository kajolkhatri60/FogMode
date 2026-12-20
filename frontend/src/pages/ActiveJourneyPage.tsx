import { ConnectionProtectionTimeline } from '../components/journey/ConnectionProtectionTimeline';
import { useEffect, useState } from 'react';

import {
  Activity,
  ArrowLeft,
  ArrowRight,
  Bell,
  ChevronRight,
  Clock3,
  Footprints,
  Info,
  Map,
  RefreshCw,
  Share2,
  TrainFront,
  TriangleAlert,
  Users,
  WifiOff,
} from 'lucide-react';

import { Link } from 'react-router-dom';

import {
  endJourney,
  submitPassengerFeedback,
} from '../api/client';

import type {
  ConnectionRisk,
  JourneyLeg,
} from '../api/types';

import { useJourney } from '../context/JourneyContext';
import { formatIst, formatSeconds } from '../utils/format';
import { loadStations } from '../utils/stations';
import { useJourneyMonitor } from '../utils/useJourneyMonitor';

import { PorterStatusTile } from './PorterAssistanceView';
import './activeJourney.css';

const RISK: Record<
  ConnectionRisk,
  {
    title: string;
    description: string;
    tone: string;
  }
> = {
  NORMAL: {
    title: 'Connection looks manageable',
    description:
      'Your estimated transfer fits within the available time.',
    tone: 'green',
  },
  CAUTION: {
    title: 'Keep an eye on your connection',
    description:
      'Your transfer window or available information is limited.',
    tone: 'amber',
  },
  HIGH_RISK: {
    title: 'Connection at risk',
    description:
      'You may not have enough time to reach your connecting train.',
    tone: 'red',
  },
  LIKELY_INFEASIBLE: {
    title: 'You may miss your train',
    description:
      'The available time may be too short for your transfer.',
    tone: 'red',
  },
  UNKNOWN: {
    title: 'Connection status uncertain',
    description:
      'There is not enough reliable information to assess your connection.',
    tone: 'neutral',
  },
};

function formatCountdown(seconds: number): string {
  if (!Number.isFinite(seconds)) return 'Unknown';

  const total = Math.max(0, Math.floor(seconds));

  const days = Math.floor(total / 86400);
  const hours = Math.floor((total % 86400) / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const remainder = total % 60;

  if (days > 0) {
    return `${days}d ${hours}h ${minutes}m`;
  }

  if (hours > 0) {
    return `${hours}h ${minutes}m`;
  }

  if (minutes > 0) {
    return `${minutes}m ${remainder}s`;
  }

  return `${remainder}s`;
}

function age(time: number | null, now: number) {
  if (time == null || !Number.isFinite(time)) {
    return 'Not available';
  }

  if (time > now + 60_000) {
    return 'Timestamp unconfirmed';
  }

  const seconds = Math.max(
    0,
    Math.floor((now - time) / 1000),
  );

  if (seconds < 60) return `${seconds} sec ago`;

  if (seconds < 3600) {
    return `${Math.floor(seconds / 60)} min ago`;
  }

  return `${Math.floor(seconds / 3600)} hr ago`;
}

function at(value: string | null | undefined) {
  return value
    ? `${formatIst(value)} IST`
    : 'Not confirmed';
}

function range(
  min: number | null,
  max: number | null,
  estimate: number | null,
) {
  if (min != null && max != null && min !== max) {
    return `${formatSeconds(min)} – ${formatSeconds(max)}`;
  }

  return formatSeconds(estimate);
}

function timetable(leg: JourneyLeg) {
  return leg.interchange_snapshot?.source === 'TIMETABLE';
}

function stale(leg: JourneyLeg, now: number) {
  const snapshot = leg.interchange_snapshot;

  return !!snapshot &&
    !timetable(leg) &&
    (
      snapshot.freshness === 'STALE' ||
      (
        !!snapshot.source_updated_at &&
        now - Date.parse(snapshot.source_updated_at) > 600_000
      )
    );
}

function reportedPlatform(leg: JourneyLeg) {
  const snapshot = leg.interchange_snapshot;

  return snapshot?.platform &&
    snapshot.platform_provenance !== 'UNKNOWN'
      ? snapshot.platform
      : null;
}

function Timing({
  leg,
  inbound,
  name,
}: {
  leg: JourneyLeg;
  inbound: boolean;
  name: (code: string) => string;
}) {
  const snapshot = leg.interchange_snapshot;

  const schedule = inbound
    ? leg.scheduled_arrival
    : leg.scheduled_departure;

  const actual = inbound
    ? snapshot?.actual_arrival
    : snapshot?.actual_departure;

  const expected = inbound
    ? snapshot?.expected_arrival
    : snapshot?.expected_departure;

  const platform = reportedPlatform(leg);

  const best = actual ?? expected;

  const delay = best && schedule
    ? Math.round(
        (Date.parse(best) - Date.parse(schedule)) / 60000,
      )
    : null;

  const cancelled = snapshot?.status === 'CANCELLED';

  return (
    <div className="aj-leg">
      <div className="aj-row">
        <strong>
          <TrainFront size={19}/>
          {inbound ? 'Your first train' : 'Connecting train'}
        </strong>

        <span className="aj-tag">
          Train {leg.train_number}
          {cancelled
            ? ' · Cancelled'
            : delay != null && delay > 0
              ? ` · +${delay} min`
              : ''}
        </span>
      </div>

      <ol className="aj-stops">
        <li>
          <div className="aj-row">
            <b>{name(leg.from_station)}</b>

            <strong>
              {at(inbound
                ? leg.scheduled_departure
                : actual ?? expected ?? schedule)}
            </strong>
          </div>

          <small>
            {inbound
              ? 'Scheduled boarding'
              : cancelled
                ? 'Service cancelled'
                : actual
                  ? 'Reported departure'
                  : expected
                    ? 'Expected departure'
                    : 'Scheduled departure'}
          </small>

          {!inbound && (
            <>
              <small>
                {platform
                  ? `Reported platform ${platform}`
                  : 'Platform not confirmed'}
                {leg.coach ? ` · Coach ${leg.coach}` : ''}
              </small>

              {(actual || expected) && (
                <small>Scheduled: {at(schedule)}</small>
              )}
            </>
          )}
        </li>

        <li>
          <div className="aj-row">
            <b>{name(leg.to_station)}</b>

            <strong>
              {at(inbound
                ? actual ?? expected ?? schedule
                : leg.scheduled_arrival)}
            </strong>
          </div>

          <small>
            {inbound
              ? cancelled
                ? 'Service cancelled'
                : actual
                  ? 'Reported arrival'
                  : expected
                    ? 'Expected arrival'
                    : 'Scheduled arrival'
              : 'Scheduled destination arrival'}
          </small>

          {inbound && (
            <>
              {(actual || expected) && (
                <small>Scheduled: {at(schedule)}</small>
              )}

              <small>
                {platform
                  ? `Reported platform ${platform}`
                  : 'Platform not confirmed'}

                {leg.coach ? ` · Coach ${leg.coach}` : ''}
              </small>
            </>
          )}
        </li>
      </ol>
    </div>
  );
}

function Assistance({
  to,
  title,
  subtitle,
  icon: Icon,
  enabled = true,
}: {
  to: string;
  title: string;
  subtitle: string;
  icon: typeof Map;
  enabled?: boolean;
}) {
  const content = (
    <>
      <Icon size={22}/>
      <strong>{title}</strong>
      <small>{subtitle}</small>
    </>
  );

  return enabled ? (
    <Link className="aj-tile" to={to}>
      {content}
    </Link>
  ) : (
    <div
      className="aj-tile aj-disabled"
      aria-disabled="true"
    >
      {content}
    </div>
  );
}

export function ActiveJourneyPage() {
  const { journeyId } = useJourney();

  if (!journeyId) {
    return (
      <div className="aj-page">
        <section className="aj-card">
          <h1>Your journey</h1>
          <p>No active journey selected.</p>

          <Link className="aj-primary" to="/plan">
            Find connections <ArrowRight size={18}/>
          </Link>
        </section>
      </div>
    );
  }

  return <Dashboard key={journeyId} id={journeyId}/>;
}

function Dashboard({ id }: { id: string }) {
  const { activeJourney, setActiveJourney } = useJourney();

  const monitor = useJourneyMonitor(id, setActiveJourney);

  const [names, setNames] =
    useState<Record<string, string>>({});

  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [actionError, setActionError] = useState('');

  const [feedbackType, setFeedbackType] =
    useState<'STATION_CONDITION' | 'TRANSFER_TIME'>(
      'STATION_CONDITION',
    );

  const [condition, setCondition] =
    useState<'CROWDED' | 'CLOSED' | 'LIFT_UNAVAILABLE'>(
      'CROWDED',
    );

  const [duration, setDuration] = useState('10');

  useEffect(() => {
    if (monitor.connection !== 'connected') return;

    let stop = false;

    void loadStations()
      .then(stations => {
        if (!stop) {
          setNames(Object.fromEntries(
            stations.map(s => [s.code, s.name]),
          ));
        }
      })
      .catch(() => {});

    return () => { stop = true; };
  }, [monitor.connection]);

  const current =
    activeJourney?.journey_id === id
      ? activeJourney
      : null;

  const journey = monitor.denied
    ? null
    : current &&
      (!monitor.saved || current.version >= monitor.saved.version)
      ? current
      : monitor.saved;

  if (!journey) {
    return (
      <div className="aj-page">
        <section className="aj-card">
          <h1>Your journey</h1>

          <p role="status">
            {monitor.denied
              ? 'This journey is no longer available on this device.'
              : monitor.connection === 'offline'
                ? 'No saved journey is available. Reconnect to retrieve it.'
                : monitor.connection === 'checking'
                  ? 'Retrieving your journey…'
                  : 'Could not retrieve your journey. Try again when connected.'}
          </p>

          <button
            className="aj-secondary"
            disabled={monitor.refreshing}
            onClick={monitor.refresh}
          >
            <RefreshCw size={16}/> Retry
          </button>

          <Link to="/journeys">My journeys</Link>
        </section>
      </div>
    );
  }

  const j = journey;
  const a = j.assessment;

  const active = j.status === 'ACTIVE';
  const replay = j.data_mode === 'REPLAY';
  const schedule = j.legs.every(timetable);

  const name = (code: string) =>
    names[code] ? `${names[code]} (${code})` : code;

  const now = monitor.now;

  const reportClock = replay
    ? Date.parse(a.evaluated_at)
    : now;

  const next = j.next_evaluation_at
    ? Date.parse(j.next_evaluation_at)
    : null;

  const overdue =
    active && next != null && now > next + 120_000;

  const disconnected =
    monitor.connection !== 'connected';

  const staleReport = j.legs.some(
    leg => stale(leg, reportClock),
  );

  const old = disconnected || overdue || staleReport;
  const r = RISK[a.risk_level] ?? RISK.UNKNOWN;

  const severe =
    a.risk_level === 'HIGH_RISK' ||
    a.risk_level === 'LIKELY_INFEASIBLE';

  const deadline =
    a.conservative_latest_arrival ??
    a.latest_feasible_arrival;

  const remaining = deadline
    ? Math.floor(
        (Date.parse(deadline) - reportClock) / 1000,
      )
    : null;

  const platformA = reportedPlatform(j.legs[0]);
  const platformB = reportedPlatform(j.legs[1]);

  const routeAvailable =
    replay &&
    j.connection_station === 'KYN' &&
    !disconnected;

  const statusText = !active
    ? 'Monitoring ended'
    : monitor.connection === 'offline'
      ? 'You’re offline'
      : monitor.connection === 'slow'
        ? 'Connection is taking longer'
        : monitor.connection === 'unavailable'
          ? 'Unable to refresh right now'
          : overdue
            ? 'Journey check delayed'
            : staleReport
              ? 'Railway updates delayed'
              : monitor.connection === 'checking'
                ? 'Checking journey information'
                : schedule
                  ? 'Checking scheduled connection'
                  : next == null
                    ? 'Monitoring schedule unavailable'
                    : 'Monitoring your connection';

  const statusDetail = !active
    ? 'Your saved journey remains available.'
    : disconnected
      ? 'Showing the last available information. We will retry when connected.'
      : overdue
        ? 'The latest scheduled check has not been confirmed.'
        : staleReport
          ? 'The railway has not provided recent information.'
          : schedule
            ? 'Live operation and platforms are not confirmed.'
            : replay
              ? 'Simulated railway updates for demonstration.'
              : 'We reassess as new information becomes available.';

  async function updateStatus(
    status: 'COMPLETED' | 'CANCELLED',
  ) {
    if (!navigator.onLine || busy || !active) return;

    if (!window.confirm(
      status === 'CANCELLED'
        ? 'Stop monitoring this journey?'
        : 'Mark this journey complete?',
    )) return;

    setBusy(true);
    setNotice('');
    setActionError('');

    try {
      setActiveJourney(await endJourney(j, status));

      setNotice(
        status === 'COMPLETED'
          ? 'Journey completed.'
          : 'Monitoring cancelled.',
      );
    } catch (cause) {
      setActionError(
        cause instanceof Error
          ? cause.message
          : 'Could not update journey.',
      );

      monitor.refresh();
    } finally {
      setBusy(false);
    }
  }

  async function feedback() {
    if (disconnected || busy || !navigator.onLine) return;

    setBusy(true);
    setNotice('');
    setActionError('');

    try {
      const seconds = Math.round(Number(duration) * 60);

      if (
        feedbackType === 'TRANSFER_TIME' &&
        (
          !Number.isFinite(seconds) ||
          seconds < 1 ||
          seconds > 7200
        )
      ) {
        throw new Error(
          'Enter a duration of up to 120 minutes.',
        );
      }

      const response = await submitPassengerFeedback(id, {
        type: feedbackType,
        station_code: j.connection_station,
        observed_at: new Date().toISOString(),
        ...(feedbackType === 'TRANSFER_TIME'
          ? { duration_seconds: seconds }
          : { condition }),
      });

      setNotice(response.message);
    } catch (cause) {
      setActionError(
        cause instanceof Error
          ? cause.message
          : 'Could not save feedback.',
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="aj-page">

      <header className="aj-header">
        <Link
          to="/journeys"
          aria-label="Back to my journeys"
        >
          <ArrowLeft size={23}/>
        </Link>

        <h1>Your journey</h1>

        {!disconnected && active && (
          <Link to="/shared" aria-label="Share journey">
            <Share2 size={21}/>
          </Link>
        )}
      </header>

      <div className="aj-route">
        <div>
          <h2>
            {name(j.legs[0].from_station)}
            {' → '}
            {name(j.legs[1].to_station)}
          </h2>

          <p>
            Changing trains at {name(j.connection_station)}
          </p>
        </div>

        <span className="aj-tag">
          {replay
            ? 'Replay'
            : schedule
              ? 'Timetable'
              : j.data_mode === 'CACHED'
                ? 'Saved railway data'
                : 'Railway updates'}
        </span>
      </div>


      {replay && active
        && j.legs[0].from_station === 'AAA'
        && j.legs[1].to_station === 'BBB' && (
        <section className="aj-card aj-demo-guide">

          <div className="aj-demo-top">
            <div>
              <small>Guided simulation</small>
              <h2>Protect your connection</h2>
            </div>
            <span className="aj-demo-label">Demo</span>
          </div>

          <div className="aj-demo-clock">
            Simulation time: {at(a.evaluated_at)}
          </div>

          <div
            role="status"
            style={{
              padding: '12px',
              background: '#e5efe9',
              borderRadius: '10px',
              marginBottom: '12px',
              fontWeight: 600,
              color: '#155747',
            }}
          >
            {j.update_history?.some(update =>
              update.changes.some(change =>
                change.startsWith(
                  'Connecting train changed to train '
                )
              )
            )
              ? 'Completed: Plan B activated'
              : j.version === 1
                ? 'Stage 1 of 3 — Initial connection'
                : monitor.now - Date.parse(
                    j.update_history?.find(
                      update => update.version > 1
                    )?.recorded_at ?? j.updated_at
                  ) < 5000
                  ? 'Stage 2 of 3 — Delay reassessed'
                  : 'Stage 3 of 3 — Review Plan B'}
          </div>

          <ol className="aj-demo-steps">

            <li data-state="done">
              <span>1</span>
              <strong>Assess</strong>
            </li>

            <li data-state={
              severe || j.legs[1].train_number !== '12101'
                ? 'done'
                : 'current'
            }>
              <span>2</span>
              <strong>Monitor</strong>
            </li>

            <li data-state={
              j.legs[1].train_number !== '12101'
                ? 'done'
                : severe
                  ? 'current'
                  : 'pending'
            }>
              <span>3</span>
              <strong>Recover</strong>
            </li>

          </ol>

          <div className="aj-demo-next">

            <strong>
              {old
                ? 'Waiting for updated information'
                : j.legs[1].train_number !== '12101'
                  ? 'Replacement connection selected'
                  : severe
                    ? 'Connection disruption detected'
                    : 'Monitoring your connection'}
            </strong>

            <p>
              {old
                ? 'Showing the last assessment. Refresh or reconnect to receive the latest simulation results.'
                : j.legs[1].train_number !== '12101'
                  ? 'FogMode continues monitoring your replacement connection.'
                  : severe
                    ? 'Select Explore alternative trains below to review your recovery options.'
                    : 'Stay on this page. The next simulated railway update will demonstrate how an incoming delay affects your connection.'}
            </p>

          </div>

          <small className="aj-demo-disclaimer">
            Simulated railway events evaluated by the
            backend decision engine.
          </small>

        </section>
      )}

      <section
        className={'aj-status ' + (old ? 'aj-status-warning' : '')}
        role="status"
      >
        <div className="aj-row">
          <strong>
            {monitor.connection === 'offline'
              ? <WifiOff size={19}/>
              : <Activity size={19}/>}

            {statusText}
          </strong>

          <button
            className="aj-icon"
            aria-label="Check for updates"
            disabled={monitor.refreshing || !navigator.onLine}
            onClick={monitor.refresh}
          >
            <RefreshCw size={17}/>
          </button>
        </div>

        <p>{statusDetail}</p>

        <small>
          Last received: {age(monitor.lastSync, now)}

          {active && next != null && !disconnected
            ? ` · ${
                overdue
                  ? 'Check overdue'
                  : next <= now
                    ? 'Check due'
                    : 'Next check in ' +
                      formatCountdown(Math.ceil((next - now) / 1000))
              }`
            : ''}
        </small>

        <div className="aj-monitor-evidence">

          <div className="aj-monitor-badges">

            <span className="aj-monitor-badge">
              {replay
                ? 'Simulation'
                : j.legs.every(
                    leg => leg.interchange_snapshot?.source === 'TIMETABLE'
                  )
                  ? 'Timetable only'
                  : j.data_mode === 'CACHED'
                    ? 'Saved railway data'
                    : 'Railway reports'}
            </span>

            <span
              className={
                'aj-monitor-badge ' +
                (
                  a.evidence_quality === 'SUFFICIENT'
                    ? ''
                    : 'aj-monitor-badge--limited'
                )
              }
            >
              {a.evidence_quality === 'SUFFICIENT'
                ? 'Sufficient for estimate'
                : a.evidence_quality === 'LIMITED'
                  ? 'Limited information'
                  : 'Insufficient information'}
            </span>

          </div>

          <details className="aj-monitor-details">

            <summary>
              <span>Information details</span>
              <span className="aj-monitor-chevron">+</span>
            </summary>

            <div className="aj-monitor-details-body">
                {j.legs.map((leg, index) => {
          const s = leg.interchange_snapshot;

          const label = timetable(leg)
            ? 'Timetable only'
            : !s?.source_updated_at
              ? 'Not confirmed'
              : stale(leg, reportClock)
                ? `Outdated · ${at(s.source_updated_at)}`
                : s.freshness === 'UNKNOWN'
                  ? 'Freshness not confirmed'
                  : replay
                    ? `Simulated · ${at(s.source_updated_at)}`
                    : age(
                        Date.parse(s.source_updated_at),
                        now,
                      );

          return (
            <div className="aj-evidence" key={index}>
              <span>
                {index === 0
                  ? 'First train'
                  : 'Connecting train'}
              </span>

              <strong>{label}</strong>
            </div>
          );
        })}

        <div className="aj-evidence">
          <span>Last assessment</span>

          <strong>
            {at(a.evaluated_at)}
            {replay ? ' (replay)' : ''}
          </strong>
        </div>

        <div className="aj-evidence">
          <span>Information quality</span>

          <strong>
            {a.evidence_quality === 'SUFFICIENT'
              ? 'Sufficient for this estimate'
              : a.evidence_quality === 'LIMITED'
                ? 'Limited'
                : 'Insufficient'}
          </strong>
        </div>

        <small>
          Railway reports and journey checks are different.
          Even a successful check can return old information.
        </small>
            </div>

          </details>

        </div>

      </section>

      <section
        className={'aj-risk aj-' + (old ? 'neutral' : r.tone)}
      >
        {old && (
          <span className="aj-tag">
            Last available assessment
          </span>
        )}

        <h2>
          <TriangleAlert size={22}/>

          {old && a.risk_level === 'NORMAL'
            ? 'Last assessment: manageable'
            : r.title}
        </h2>

        <p>{r.description}</p>

        {old && (
          <p>
            <strong>
              Information may have changed. Verify before acting.
            </strong>
          </p>
        )}

        <div className="aj-metrics">
          <div>
            <small>Time between trains</small>

            <strong>
              {formatSeconds(a.available_seconds)}
            </strong>
          </div>

          <div>
            <small>Estimated transfer</small>

            <strong>
              {range(
                a.transfer.min_seconds,
                a.transfer.max_seconds,
                a.transfer.estimate_seconds,
              )}
            </strong>
          </div>
        </div>

        <div className="aj-buffer">
          {a.buffer_seconds == null
            ? 'Spare time not established'
            : a.buffer_seconds < 0
              ? `Estimated shortfall: ${formatSeconds(-a.buffer_seconds)}`
              : `Estimated spare time: ${formatSeconds(a.buffer_seconds)}`}
        </div>

        {a.buffer_range_seconds && (
          <small>
            Possible spare time:
            {' '}
            {formatSeconds(a.buffer_range_seconds.min)}
            {' to '}
            {formatSeconds(a.buffer_range_seconds.max)}
          </small>
        )}

        <details>
          <summary>Why am I seeing this?</summary>

          <ul>
            {a.reasons.map((reason, index) => (
              <li key={index}>{reason.message}</li>
            ))}
          </ul>
        </details>
      </section>

      {active && (
        !disconnected ? (
          <Link
            className="aj-primary"
            to={
              routeAvailable &&
              !old &&
              !severe &&
              a.recommended_action === 'NAVIGATE'
                ? '/stations'
                : '/rescue'
            }
          >
            <ArrowRight size={20}/>

            {severe || old || a.risk_level === 'UNKNOWN'
              ? 'Explore alternative trains'
              : routeAvailable &&
                  a.recommended_action === 'NAVIGATE'
                ? 'Find your platform'
                : 'Review connection options'}

            <ChevronRight size={19}/>
          </Link>
        ) : (
          <div className="aj-card">
            <strong>Verify station announcements</strong>

            <p>
              Reconnect to check new alternatives.
              Previously saved options are shown below
              if available.
            </p>
          </div>
        )
      )}

      <h2 className="aj-section-title">
        Journey timeline
      </h2>

      <section className="aj-card aj-timeline">

        <Timing
          leg={j.legs[0]}
          inbound
          name={name}
        />

        <div className="aj-transfer">
          <strong>
            <Footprints size={18}/>
            Transfer at {name(j.connection_station)}
          </strong>

          <p>
            {platformA && platformB
              ? `Reported platforms ${platformA} → ${platformB}`
              : 'Platforms not confirmed'}
          </p>

          <small>
            Estimated transfer:
            {' '}
            {range(
              a.transfer.min_seconds,
              a.transfer.max_seconds,
              a.transfer.estimate_seconds,
            )}
          </small>

          {deadline && (
            <small>
              Estimated arrival deadline at interchange: {at(deadline)}

              {active && !old && remaining != null
                ? ` · ${
                    remaining <= 0
                      ? 'Estimate passed'
                      : formatCountdown(remaining) + ' until estimated deadline'
                  }`
                : ''}

              {replay ? ' · Replay clock' : ''}
            </small>
          )}
        </div>

        <Timing
          leg={j.legs[1]}
          inbound={false}
          name={name}
        />
      </section>

      <h2 className="aj-section-title">
        Transfer assistance
      </h2>

      <div className="aj-tiles">

        <Assistance
          to="/stations"
          icon={Map}
          title="Station navigation"
          subtitle={
            routeAvailable
              ? 'Explore simulated route'
              : 'Verified route unavailable'
          }
          enabled={routeAvailable}
        />

        <PorterStatusTile
          journeyId={j.journey_id}
          connected={!disconnected}
          active={active}
          replay={replay}
        />

        <Assistance
          to="/shared"
          icon={Users}
          title="Family tracking"
          subtitle="Share journey progress"
          enabled={active && !disconnected}
        />

        <a className="aj-tile" href="#journey-alerts">
          <Bell size={22}/>
          <strong>Connection history</strong>
          <small>Connection updates</small>
        </a>
      </div>



      <ConnectionProtectionTimeline journey={j}/>

      {disconnected && (
        <section className="aj-card">
          <h2>Saved alternative trains</h2>

          {monitor.savedRescue ? (
            <>
              <small>
                Saved {age(monitor.rescueSavedAt, now)}.
                These options may be outdated.
                Ticket availability is not confirmed.
              </small>

              {monitor.savedRescue.options
                .filter(o => o.kind === 'ALTERNATE_TRAIN')
                .map(o => (
                  <div
                    className="aj-evidence"
                    key={o.option_id}
                  >
                    <span>
                      Train {o.train_number ?? 'Unknown'}
                      {' · '}
                      {o.departure_station}
                      {' → '}
                      {o.arrival_station}
                    </span>

                    <strong>{at(o.departure_at)}</strong>
                  </div>
                ))}

              {!monitor.savedRescue.options.some(
                o => o.kind === 'ALTERNATE_TRAIN',
              ) && (
                <p>No alternative trains were saved.</p>
              )}
            </>
          ) : (
            <p>
              No alternatives have been saved
              on this device yet.
            </p>
          )}
        </section>
      )}

      {active && (
        <section className="aj-card">
          <details>
            <summary>Journey settings and feedback</summary>

            <div className="aj-form">
              <label>
                Report type

                <select
                  value={feedbackType}
                  onChange={event =>
                    setFeedbackType(
                      event.target.value as typeof feedbackType,
                    )
                  }
                >
                  <option value="STATION_CONDITION">
                    Station condition
                  </option>

                  <option value="TRANSFER_TIME">
                    Actual transfer duration
                  </option>
                </select>
              </label>

              {feedbackType === 'STATION_CONDITION' ? (
                <label>
                  Condition

                  <select
                    value={condition}
                    onChange={event =>
                      setCondition(
                        event.target.value as typeof condition,
                      )
                    }
                  >
                    <option value="CROWDED">Crowded</option>
                    <option value="CLOSED">Area closed</option>
                    <option value="LIFT_UNAVAILABLE">
                      Lift unavailable
                    </option>
                  </select>
                </label>
              ) : (
                <label>
                  Actual transfer minutes

                  <input
                    type="number"
                    min="1"
                    max="120"
                    value={duration}
                    onChange={event =>
                      setDuration(event.target.value)
                    }
                  />
                </label>
              )}

              <small>
                Reports do not immediately alter
                the risk estimate.
              </small>

              <button
                className="aj-secondary"
                disabled={busy || disconnected}
                onClick={() => void feedback()}
              >
                Submit observation
              </button>

              <button
                className="aj-secondary"
                disabled={busy || disconnected}
                onClick={() => void updateStatus('COMPLETED')}
              >
                Complete journey
              </button>

              <button
                className="aj-secondary"
                disabled={busy || disconnected}
                onClick={() => void updateStatus('CANCELLED')}
              >
                Cancel monitoring
              </button>
            </div>
          </details>
        </section>
      )}

      {notice && <p role="status">{notice}</p>}

      {actionError && (
        <p role="alert" className="aj-error">
          {actionError}
        </p>
      )}

      <p className="aj-foot">
        <Info size={15}/>

        {replay
          ? 'Simulated railway updates for demonstration.'
          : schedule
            ? 'Scheduled estimates only. Confirm operation, platforms and tickets independently.'
            : 'Estimates are not a guarantee of boarding. Verify station announcements.'}
      </p>

      <p className="aj-foot">
        <Clock3 size={15}/> All times shown in IST.
      </p>
    </div>
  );
}
