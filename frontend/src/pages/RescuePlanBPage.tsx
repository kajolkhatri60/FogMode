import { useNavigate } from 'react-router-dom';
import { RescueTrainCard } from '../components/RescueTrainCard';
import { useCallback, useEffect, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  RefreshCw,
  ShieldAlert,
  TrainFront,
  UserCheck,
} from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';

import {
  ApiError,
  createPorterBooking,
  getJourney,
  getPorterBooking,
  getRescuePlan,
  switchJourney,
} from '../api/client';

import type { PorterBooking } from '../api/client';
import type {
  JourneyResponse,
  RescueOptionResponse,
  RescueResponse,
} from '../api/types';

import { useJourney } from '../context/JourneyContext';
import { PorterAssistanceView } from './PorterAssistanceView';
import { saveOfflineRescue } from '../utils/offlineJourney';

function errorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : 'The request could not be completed.';
}

function formatTime(value: string | null): string {
  if (!value) return 'Unknown';

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return 'Unknown';

  return new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(date) + ' IST';
}

function formatBuffer(seconds: number | null): string {
  if (seconds === null) return 'Unknown';

  const minutes = Math.round(Math.abs(seconds) / 60);

  return `${seconds < 0 ? '−' : '+'}${minutes} min`;
}

function bookingKey(journeyId: string): string {
  return `fogmode.porter-booking.v1.${journeyId}`;
}

export function RescuePlanBPage() {
  const { journeyId } = useJourney();

  if (!journeyId) {
    return (
      <div className="fm-page">
        <div className="fm-header">
          <div>
            <h1>Rescue & Plan B</h1>
            <p>Track a journey to receive recovery recommendations.</p>
          </div>
        </div>

        <section className="fm-card">
          <h2 className="fm-card__title">No tracked journey</h2>

          <p className="fm-card__sub">
            FogMode needs your connection details before it can
            evaluate alternative services.
          </p>

          <Link to="/plan" className="button button--primary">
            Find a journey <ArrowRight size={16} />
          </Link>
        </section>
      </div>
    );
  }

  return (
    <RescueWorkspace
      key={journeyId}
      journeyId={journeyId}
    />
  );
}

function RescueWorkspace({ journeyId }: { journeyId: string }) {
  const { setActiveJourney } = useJourney();
  const navigate = useNavigate();

  const focusPorter =
    new URLSearchParams(useLocation().search)
      .get('focus') === 'porter';

  const [journey, setJourney] =
    useState<JourneyResponse | null>(null);

  const [plan, setPlan] =
    useState<RescueResponse | null>(null);

  const [booking, setBooking] =
    useState<PorterBooking | null>(null);

  const [operatorToken, setOperatorToken] = useState('');
  const [demoOtp, setDemoOtp] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const [bookingCheck, setBookingCheck] =
    useState<'loading' | 'ready' | 'error'>('loading');

  const [lookupAttempt, setLookupAttempt] = useState(0);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError('');
    setPlan(null);

    try {
      const current = await getJourney(journeyId);
      const nextPlan = await getRescuePlan(journeyId);

      setJourney(current);
      setActiveJourney(current);

      if (
        nextPlan.journey_id !== journeyId
        || nextPlan.journey_version !== current.version
      ) {
        setError(
          'Monitoring updated your journey. Refresh the options.'
        );
        return;
      }

      setPlan(nextPlan);
      void saveOfflineRescue(nextPlan);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [journeyId, setActiveJourney]);

  useEffect(() => {
    void refresh();

    setBookingCheck('loading');

    const storedBooking = localStorage.getItem(
      bookingKey(journeyId)
    );

    if (!storedBooking) {
      setBookingCheck('ready');
      return;
    }

    let cancelled = false;

    getPorterBooking(journeyId, storedBooking)
      .then((result) => {
        if (!cancelled) {
          setBooking(result);
          setBookingCheck('ready');
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return;

        if (err instanceof ApiError && err.status === 404) {
          localStorage.removeItem(bookingKey(journeyId));
          setBooking(null);
          setBookingCheck('ready');
        } else {
          setBookingCheck('error');
          setError(errorMessage(err));
        }
      });

    return () => {
      cancelled = true;
    };
  }, [journeyId, refresh, lookupAttempt]);

  const isReplay = journey?.data_mode === 'REPLAY';

  const mutable =
    journey?.status === 'ACTIVE'
    && plan !== null
    && plan.journey_version === journey.version
    && !loading
    && !busy;

  function renderTrainOption(option: RescueOptionResponse) {
    if (option.kind !== 'ALTERNATE_TRAIN') return null;

    return (
      <RescueTrainCard
        key={option.option_id}
        option={option}
        replay={isReplay}
        disabled={!mutable}
        onSwitch={() => void handleSwitch(option)}
      />
    );
  }

  async function handleSwitch(option: RescueOptionResponse) {
    if (
      !plan
      || !mutable
      || !(isReplay ? option.feasible : option.selectable === true)
      || option.kind !== 'ALTERNATE_TRAIN'
    ) return;

    setBusy(true);
    setError('');
    setNotice('');

    try {
      const result = await switchJourney(
        journeyId,
        option.option_id,
        plan.journey_version,
      );

      setJourney(result);
      setActiveJourney(result);
      setPlan(null);

      setNotice(
        `Monitoring switched to train ${
          result.legs[1].train_number
        }. No railway ticket was changed.`
      );

      navigate('/active');
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        await refresh();
        setError(
          'Journey changed. Review the refreshed options before switching.'
        );
      } else {
        setError(errorMessage(err));
      }
    } finally {
      setBusy(false);
    }
  }

  async function requestAssistance(option: RescueOptionResponse) {
    if (
      !plan
      || !mutable
      || !isReplay
      || booking
      || bookingCheck !== 'ready'
      || !navigator.onLine
      || option.kind !== 'ASSISTANCE'
    ) return;

    setBusy(true);
    setError('');
    setNotice('');

    try {
      const result = await createPorterBooking(
        journeyId,
        option.option_id,
        plan.journey_version,
      );

      localStorage.setItem(
        bookingKey(journeyId),
        result.booking_id,
      );

      setDemoOtp(result.demo_otp ?? '');
      setOperatorToken(result.operator_token ?? '');

      // Do not persist the one-time pickup code.
      setBooking({
        ...result,
        demo_otp: undefined,
        operator_token: undefined,
      });

      setNotice('Simulated assistance request created.');
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        await refresh();
      }

      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (focusPorter) {
    return (
      <PorterAssistanceView
        journey={journey}
        plan={plan}
        booking={booking}
        demoOtp={demoOtp}
        operatorToken={operatorToken}
        error={error}
        notice={notice}
        loading={loading}
        busy={busy}
        bookingCheck={bookingCheck}
        onRequest={(option) => void requestAssistance(option)}
        onBookingUpdate={setBooking}
        onRefresh={() => void refresh()}
        onRetryBooking={() => setLookupAttempt(value => value + 1)}
      />
    );
  }

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <span className="fm-header__eyebrow">
            Connection recovery
          </span>

          <h1>
            {focusPorter
              ? 'Porter assistance'
              : 'Rescue & Plan B'}
          </h1>

          <p>
            Review alternative connections and recovery actions
            using your latest available journey evidence.
          </p>
        </div>

        <Link to="/active" className="button button--outline">
          Back to dashboard
        </Link>
      </div>

      {journey && (
        <section className="fm-card" style={{ marginBottom: 16 }}>
          <span className="fm-pill">
            {isReplay
              ? 'REPLAY · Simulation'
              : journey.data_mode === 'CACHED'
                ? 'Cached / timetable evidence'
                : journey.data_mode}
          </span>

          <h2 className="fm-card__title" style={{ marginTop: 12 }}>
            {journey.legs[0].train_number}
            {' → '}
            {journey.legs[1].train_number}
          </h2>

          <p className="fm-card__sub">
            Interchange: {journey.connection_station}
            {' · '}
            {journey.status}
          </p>

          <div style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: 24,
            marginTop: 16,
          }}>
            <div>
              <small>Connection risk</small>
              <h3>
                {journey.assessment.risk_level.replaceAll('_', ' ')}
              </h3>
            </div>

            <div>
              <small>Transfer buffer</small>
              <h3>{formatBuffer(journey.assessment.buffer_seconds)}</h3>
            </div>

            <div>
              <small>Evidence quality</small>
              <h3>{journey.assessment.evidence_quality}</h3>
            </div>
          </div>
        </section>
      )}

      {notice && (
        <div
          className="fm-card"
          role="status"
          style={{
            color: '#145c46',
            background: '#e6f3ec',
            marginBottom: 12,
          }}
        >
          <CheckCircle2 size={18} /> {notice}
        </div>
      )}

      {error && (
        <div
          className="fm-card"
          role="alert"
          style={{
            color: '#a82c2c',
            marginBottom: 12,
          }}
        >
          {error}
        </div>
      )}

      <section className="fm-card" style={{ marginBottom: 16 }}>
        <div style={{
          display: 'flex',
          justifyContent: 'space-between',
          gap: 12,
          flexWrap: 'wrap',
        }}>
          <div>
            <h2 className="fm-card__title">
              {focusPorter
                ? 'Assistance options'
                : 'Recovery options'}
            </h2>

            {focusPorter && (
              <Link to="/rescue">
                View all recovery options
              </Link>
            )}

            <p className="fm-card__sub">
              Recommendations are evaluated by the backend.
            </p>
          </div>

          <button
            type="button"
            className="button button--outline"
            disabled={loading || busy}
            onClick={() => void refresh()}
          >
            <RefreshCw size={15} />
            {loading ? 'Loading…' : 'Refresh options'}
          </button>
        </div>

        {loading && <p role="status">Loading recovery options…</p>}

        {plan && (
          <>
            <p style={{ marginTop: 14 }}>
              <ShieldAlert size={16} /> {plan.disclaimer}
            </p>

            <p style={{ color: 'var(--muted)', fontSize: 13 }}>
              {plan.recommended
                ? 'Review recovery options now.'
                : 'Alternative services for contingency planning.'}
            </p>

            {!isReplay && (
              <p style={{ color: 'var(--muted)', fontSize: 13 }}>
                Confirm train operation and tickets before travelling.
                Switching changes your monitored train only.

              </p>
            )}

            {!(focusPorter
              ? plan.options.filter(
                  option => option.kind === 'ASSISTANCE',
                )
              : plan.options).length && (
              <p>
                {focusPorter
                  ? 'No porter service is confirmed. Ask station staff for assistance.'
                  : 'No recovery options are currently available.'}
              </p>
            )}

            <div style={{
              display: 'grid',
              gap: 12,
              marginTop: 16,
            }}>
              {plan.options
                .filter(option =>
                  !focusPorter || option.kind === 'ASSISTANCE'
                )
                .map((option) => (
                renderTrainOption(option) ?? <article
                  key={option.option_id}
                  className="fm-card"
                  style={{
                    boxShadow: 'none',
                    border: '1px solid var(--line)',
                  }}
                >
                  <span className="fm-pill">
                    {option.kind === 'ALTERNATE_TRAIN'
                      ? option.feasible
                        ? 'Feasible in replay'
                        : 'Unverified alternative'
                      : option.kind === 'ASSISTANCE'
                        ? 'Assistance availability unknown'
                        : 'Verification required'}
                  </span>

                  <h3 style={{
                    marginTop: 12,
                    display: 'flex',
                    gap: 8,
                    alignItems: 'center',
                  }}>
                    {option.kind === 'ASSISTANCE'
                      ? <UserCheck size={18} />
                      : <TrainFront size={18} />}
                    {option.title}
                  </h3>

                  <p>{option.summary}</p>

                  {option.kind === 'ALTERNATE_TRAIN' && (
                    <div style={{
                      display: 'grid',
                      gap: 6,
                      margin: '14px 0',
                    }}>
                      <strong>
                        {option.departure_station}
                        {' → '}
                        {option.arrival_station}
                      </strong>

                      <span>
                        Departure: {formatTime(option.departure_at)}
                      </span>

                      <span>
                        Arrival: {formatTime(option.arrival_at)}
                      </span>

                      <span>
                        Estimated buffer: {
                          formatBuffer(option.buffer_seconds)
                        }
                      </span>

                      <span>Ticket availability: Unverified</span>
                    </div>
                  )}

                  <p style={{
                    color: '#8f6212',
                    fontSize: 13,
                  }}>
                    {option.caveat}
                  </p>

                  {option.kind === 'ALTERNATE_TRAIN'
                    && option.feasible
                    && isReplay && (
                      <button
                        type="button"
                        className="button button--primary"
                        disabled={!mutable}
                        onClick={() => void handleSwitch(option)}
                      >
                        Switch monitoring <ArrowRight size={15} />
                      </button>
                    )}

                  {option.kind === 'ASSISTANCE'
                    && isReplay
                    && !booking && (
                      <Link
                        to="/rescue?focus=porter"
                        className="button button--outline"
                      >
                        View porter assistance
                      </Link>
                    )}
                </article>
              ))}
            </div>
          </>
        )}
      </section>

      {booking && (
        <section className="fm-card">
          <h2>Porter assistance</h2>
          <Link
            to="/rescue?focus=porter"
            className="button button--outline"
          >
            View assistance status
          </Link>
        </section>
      )}

      <Link to="/active" className="button button--primary">
        View journey dashboard <ArrowRight size={15} />
      </Link>
    </div>
  );
}
