import { useState } from 'react';
import {
  ArrowRight,
  Bell,
  CheckCircle2,
  Clock3,
  Info,
  ShieldCheck,
  TrainFront,
  TriangleAlert,
} from 'lucide-react';

import type {
  ConnectionRisk,
  JourneyResponse,
} from '../../api/types';

import { formatIst } from '../../utils/format';
import './connectionProtection.css';

type HistoryEvent =
  NonNullable<JourneyResponse['update_history']>[number];

const RISK: Record<
  ConnectionRisk,
  { label: string; tone: string; title: string }
> = {
  NORMAL: {
    label: 'Manageable',
    tone: 'green',
    title: 'Connection looks manageable',
  },
  CAUTION: {
    label: 'Caution',
    tone: 'amber',
    title: 'Connection requires attention',
  },
  HIGH_RISK: {
    label: 'At risk',
    tone: 'red',
    title: 'Connection at risk',
  },
  LIKELY_INFEASIBLE: {
    label: 'Likely miss',
    tone: 'red',
    title: 'You may miss your train',
  },
  UNKNOWN: {
    label: 'Uncertain',
    tone: 'neutral',
    title: 'Connection status uncertain',
  },
};

function switchedTrain(event: HistoryEvent) {
  for (const change of event.changes) {
    const match = change.match(
      /Connecting train changed to train ([A-Za-z0-9-]+)/i
    );

    if (match) return match[1];
  }

  return null;
}

function eventDescription(event: HistoryEvent) {
  const changes = event.changes;
  const train = switchedTrain(event);

  if (train) {
    return `Train ${train} now monitored. Connection reassessed.`;
  }

  if (
    changes.some(change => change.includes('arrival estimate'))
  ) {
    return 'Arrival estimate changed. Connection reassessed.';
  }

  if (
    changes.some(change => change.includes('platform changed'))
  ) {
    return 'Reported platform changed.';
  }

  if (
    changes.some(change => change.includes('transfer estimate')
      || change.includes('Transfer estimate'))
  ) {
    return 'Passenger transfer estimate updated.';
  }

  if (
    changes.some(change => change.includes('Previous assessment'))
  ) {
    return 'Previous connection assessment recorded.';
  }

  return 'Journey assessment updated.';
}

export function ConnectionProtectionTimeline({
  journey,
}: {
  journey: JourneyResponse;
}) {
  const [showAll, setShowAll] = useState(false);

  const history = [...(journey.update_history ?? [])]
    .sort((a, b) => a.version - b.version);

  const visible = showAll ? history : history.slice(-4);

  let switchIndex = -1;

  history.forEach((event, index) => {
    if (switchedTrain(event)) {
      switchIndex = index;
    }
  });

  const replacement = switchIndex >= 0
    ? history[switchIndex]
    : null;

  const before = switchIndex > 0
    ? history[switchIndex - 1]
    : null;

  const latest = history[history.length - 1];

  const alert = journey.latest_alert;

  const timetable = journey.legs.every(
    leg => leg.interchange_snapshot?.source === 'TIMETABLE'
  );

  const mode = journey.data_mode === 'REPLAY'
    ? 'Simulation'
    : timetable
      ? 'Timetable'
      : 'Recorded journey';

  return (
    <section
      className="cp-panel"
      id="journey-alerts"
    >
      <div className="cp-header">
        <div className="cp-header-icon">
          <ShieldCheck size={23}/>
        </div>

        <div>
          <h2>Connection protection</h2>
          <span className="cp-mode">{mode}</span>
        </div>
      </div>

      {replacement ? (
        <div className="cp-recovery">
          <div className="cp-recovery-heading">
            <strong>Last recorded train switch</strong>
            <small>
              {formatIst(replacement.recorded_at)} IST
            </small>
          </div>

          {before ? (
            <div className="cp-comparison">

              <div className={
                'cp-outlook cp-' + RISK[before.risk_level].tone
              }>
                <small>Before</small>
                <strong>
                  {RISK[before.risk_level].label}
                </strong>
              </div>

              <ArrowRight size={20}/>

              <div className={
                'cp-outlook cp-' +
                RISK[replacement.risk_level].tone
              }>
                <small>At switch</small>
                <strong>
                  {RISK[replacement.risk_level].label}
                </strong>
              </div>

            </div>
          ) : (
            <small>
              Previous connection outlook not available.
            </small>
          )}

          <div className="cp-switch">
            <TrainFront size={21}/>

            <div>
              <strong>
                Train {switchedTrain(replacement)}
              </strong>
              <small>Replacement train recorded</small>
            </div>

            <CheckCircle2 size={19}/>
          </div>

        </div>
      ) : latest ? (
        <div className={
          'cp-current cp-' + RISK[latest.risk_level].tone
        }>
          {RISK[latest.risk_level].tone === 'green'
            ? <CheckCircle2 size={22}/>
            : <TriangleAlert size={22}/>}

          <div>
            <small>Latest recorded outlook</small>
            <strong>
              {RISK[latest.risk_level].label}
            </strong>
          </div>
        </div>
      ) : (
        <div className="cp-empty">
          <Clock3 size={22}/>

          <div>
            <strong>Journey monitoring started</strong>
            <small>
              {formatIst(journey.created_at)} IST
            </small>
          </div>
        </div>
      )}

      {history.length > 0 && (
        <>
          <div className="cp-history-heading">
            <h3>Connection history</h3>

            <span>
              {history.length} updates
            </span>
          </div>

          {history.length > 4 && (
            <button
              type="button"
              className="cp-history-toggle"
              aria-expanded={showAll}
              onClick={() => setShowAll(!showAll)}
            >
              {showAll
                ? 'Show recent updates'
                : `Show ${history.length - 4} earlier updates`}
            </button>
          )}

          <ol className="cp-timeline">
            {visible.map(event => {
              const risk = RISK[event.risk_level];

              const train = switchedTrain(event);

              const Icon = train
                ? TrainFront
                : risk.tone === 'green'
                  ? CheckCircle2
                  : risk.tone === 'red'
                    ? TriangleAlert
                    : risk.tone === 'neutral'
                      ? Info
                      : Clock3;

              return (
                <li
                  key={event.version}
                  className="cp-event"
                >
                  <div className={
                    'cp-event-icon cp-' + risk.tone
                  }>
                    <Icon size={20}/>
                  </div>

                  <div className="cp-event-body">

                    <time dateTime={event.recorded_at}>
                      {formatIst(event.recorded_at)} IST
                    </time>

                    <strong className="cp-event-title">
                      {train
                        ? 'Connecting train switched'
                        : risk.title}
                    </strong>

                    <p>{eventDescription(event)}</p>

                    <span className={
                      'cp-badge cp-' + risk.tone
                    }>
                      {risk.label}
                    </span>

                    {!!event.changes.length && (
                      <details className="cp-details">
                        <summary>
                          View assessment details
                        </summary>

                        <ul>
                          {event.changes.map((change, i) => (
                            <li key={i}>{change}</li>
                          ))}
                        </ul>
                      </details>
                    )}

                  </div>
                </li>
              );
            })}
          </ol>

        </>
      )}

      <details className="cp-notifications">
        <summary>
          <Bell size={19}/>

          <span>
            <strong>Notifications</strong>
            <small>
              {alert
                ? 'Connection alert recorded'
                : 'No current alert recorded'}
            </small>
          </span>
        </summary>

        <div className="cp-notification-body">
          {alert ? (
            <>
              <strong>{alert.message}</strong>

              <small>
                {formatIst(alert.created_at)} IST
              </small>

              <small>
                {alert.publish_status === 'PUBLISHED'
                  ? 'Alert published. Phone delivery not confirmed.'
                  : alert.publish_status === 'FAILED'
                    ? 'Notification publication failed.'
                    : alert.publish_status === 'SUPPRESSED'
                      ? 'Notification was suppressed.'
                      : 'Notification publication pending.'}
              </small>
            </>
          ) : (
            <small>
              Recorded assessments and notification delivery
              are separate.
            </small>
          )}
        </div>
      </details>

      <small className="cp-footer">
        Recorded assessments only. Earlier history may
        not be available.
      </small>

    </section>
  );
}
