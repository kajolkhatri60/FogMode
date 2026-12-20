import { useEffect, useRef, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock3,
  Info,
  Luggage,
  MapPin,
  RefreshCw,
  ShieldCheck,
  WifiOff,
} from 'lucide-react';
import { Link } from 'react-router-dom';

import {
  advancePorterReplay,
  getPorterBooking,
  updatePorterBooking,
  type PorterBooking,
} from '../api/client';

import type {
  JourneyResponse,
  RescueOptionResponse,
  RescueResponse,
} from '../api/types';

import { formatIst, formatSeconds } from '../utils/format';
import { loadStations, stationLabel } from '../utils/stations';

import './activeJourney.css';
import './porterAssistance.css';

const LABELS: Record<string, string> = {
  APPROACHING: 'Porter is approaching',
  AT_PICKUP: 'Porter has arrived',
  CONFIRMED: 'Assistance confirmed',
  IN_PROGRESS: 'Transfer in progress',
  COMPLETED: 'Assistance completed',
  CANCELLED: 'Assistance cancelled',
  EXPIRED: 'Assistance expired',
  UNAVAILABLE: 'Assistance unavailable',
};

function stageOf(booking: PorterBooking): string {
  return booking.tracking_stage ?? booking.status;
}

function activeBooking(booking: PorterBooking): boolean {
  return ['CONFIRMED', 'IN_PROGRESS'].includes(booking.status);
}

function useOnlineStatus() {
  const [online, setOnline] = useState(navigator.onLine);

  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    window.addEventListener('online', update);
    window.addEventListener('offline', update);

    return () => {
      window.removeEventListener('online', update);
      window.removeEventListener('offline', update);
    };
  }, []);

  return online;
}

function ReplayTrackingMap({
  booking,
  stale,
}: {
  booking: PorterBooking;
  stale: boolean;
}) {
  const stage = stageOf(booking);
  const markerPosition: Record<string, string> = {
    APPROACHING: 'approaching',
    AT_PICKUP: 'pickup',
    IN_PROGRESS: 'transfer',
    COMPLETED: 'destination',
  };

  const position = markerPosition[stage];

  return (
    <section className="aj-card">
      <div className="aj-row">
        <h2>Assistance tracking</h2>
        <span className="aj-tag">
          {stale ? 'Last known' : 'Replay'}
        </span>
      </div>

      <div className="porter-map">
        <div className="porter-track track-top"/>
        <div className="porter-track track-middle"/>
        <div className="porter-track track-bottom"/>
        <div className="porter-bridge"/>

        <div className="porter-map-platform pickup-platform">
          Platform {booking.pickup_platform ?? 'unknown'}
        </div>

        <div className="porter-map-platform drop-platform">
          Platform {booking.destination_platform ?? 'unknown'}
        </div>

        <div className="porter-map-route"/>

        <div className="porter-pickup-pin">
          <MapPin size={21}/>
          <span>Pickup point</span>
        </div>

        <div className="porter-destination-pin">
          <MapPin size={21}/>
          <span>Drop-off</span>
        </div>

        {position && (
          <div
            className={
              `porter-map-marker marker-${position}` +
              (stale ? ' marker-stale' : '')
            }
          >
            <Luggage size={21}/>
          </div>
        )}
      </div>

      <div className="aj-row">
        <strong>{LABELS[stage] ?? stage}</strong>
        <small>Simulated position</small>
      </div>

      <small>
        Illustrative layout, not verified station geometry
        or live GPS tracking.
      </small>
    </section>
  );
}

interface Props {
  journey: JourneyResponse | null;
  plan: RescueResponse | null;
  booking: PorterBooking | null;
  demoOtp: string;
  operatorToken: string;
  error: string;
  notice: string;
  loading: boolean;
  busy: boolean;
  bookingCheck: 'loading' | 'ready' | 'error';
  onRequest: (option: RescueOptionResponse) => void;
  onBookingUpdate: (booking: PorterBooking) => void;
  onRefresh: () => void;
  onRetryBooking: () => void;
}

export function PorterAssistanceView({
  journey,
  plan,
  booking,
  demoOtp,
  operatorToken,
  error,
  notice,
  loading,
  busy,
  bookingCheck,
  onRequest,
  onBookingUpdate,
  onRefresh,
  onRetryBooking,
}: Props) {
  const online = useOnlineStatus();

  const [stationName, setStationName] = useState('');
  const [lastChecked, setLastChecked] = useState<number | null>(null);
  const [syncError, setSyncError] = useState('');
  const [replayError, setReplayError] = useState('');
  const [paused, setPaused] = useState(false);
  const [working, setWorking] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  const locked = useRef(false);

  const bookingId = booking?.booking_id;
  const journeyId = booking?.journey_id;
  const stationCode = journey?.connection_station ?? booking?.station;

  const replay = journey?.data_mode === 'REPLAY';

  const option = plan?.options.find(
    item => item.kind === 'ASSISTANCE',
  );

  const canRequest =
    online && !busy && !loading &&
    bookingCheck === 'ready' && !booking &&
    replay && journey?.status === 'ACTIVE' &&
    Boolean(option) &&
    plan?.journey_version === journey.version;

  useEffect(() => {
    let stopped = false;
    setStationName('');

    if (stationCode) {
      void loadStations()
        .then(stations => {
          const station = stations.find(
            item => item.code === stationCode,
          );

          if (!stopped) {
            setStationName(
              station ? stationLabel(station) : stationCode,
            );
          }
        })
        .catch(() => {});
    }

    return () => { stopped = true; };
  }, [stationCode]);

  useEffect(() => {
    if (!bookingId || !journeyId || !online) return;

    let stopped = false;
    let timer: number | undefined;
    let observedStage = '';
    let observedSince = Date.now();

    function schedule(delay: number) {
      if (!stopped) {
        timer = window.setTimeout(() => void tick(), delay);
      }
    }

    async function tick() {
      if (stopped) return;

      if (locked.current) {
        schedule(2000);
        return;
      }

      locked.current = true;
      setWorking(true);

      let current: PorterBooking;

      try {
        // Always reconcile with durable backend state first.
        current = await getPorterBooking(journeyId!, bookingId!);

        if (stopped) return;

        onBookingUpdate(current);
        setLastChecked(Date.now());
        setSyncError('');

        if (!activeBooking(current)) return;

        const stage = stageOf(current);

        if (stage !== observedStage) {
          observedStage = stage;
          observedSince = Date.now();
        }

        const elapsed = Date.now() - observedSince;

        const action =
          stage === 'APPROACHING' && elapsed >= 4000
            ? 'arrive'
            : stage === 'AT_PICKUP' && elapsed >= 4000
              ? 'verify'
              : stage === 'IN_PROGRESS' && elapsed >= 8000
                ? 'complete'
                : null;

        if (
          action &&
          !paused &&
          operatorToken &&
          demoOtp &&
          navigator.onLine &&
          !stopped
        ) {
          try {
            const updated = await advancePorterReplay(
              journeyId!,
              bookingId!,
              operatorToken,
              action,
              action === 'verify' ? demoOtp : undefined,
            );

            if (stopped) return;

            onBookingUpdate(updated);
            setLastChecked(Date.now());
            observedStage = stageOf(updated);
            observedSince = Date.now();

            if (!activeBooking(updated)) return;
          } catch {
            // A timeout may mean the action was committed.
            // Pause mutations and reconcile through GET.
            if (!stopped) {
              setReplayError(
                'The replay was interrupted. Check status before resuming.',
              );
              setPaused(true);
            }
            return;
          }
        }

        schedule(2500);
      } catch {
        if (!stopped) {
          setSyncError(
            'Unable to refresh assistance. Showing the last known status.',
          );

          schedule(5000);
        }
      } finally {
        locked.current = false;

        if (!stopped) setWorking(false);
      }
    }

    void tick();

    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [
    bookingId, journeyId, online,
    operatorToken, demoOtp, paused,
    refreshKey, onBookingUpdate,
  ]);

  async function cancelAssistance() {
    if (
      !booking || !online || locked.current ||
      !window.confirm('Cancel this simulated assistance?')
    ) return;

    locked.current = true;
    setWorking(true);
    setPaused(true);

    try {
      const updated = await updatePorterBooking(
        booking.journey_id,
        booking.booking_id,
        'CANCELLED',
      );

      onBookingUpdate(updated);
      setLastChecked(Date.now());
      setReplayError('');
    } catch {
      setReplayError(
        'Cancellation could not be confirmed. Refresh the booking status.',
      );
    } finally {
      locked.current = false;
      setWorking(false);
      setRefreshKey(value => value + 1);
    }
  }

  const stage = booking ? stageOf(booking) : '';
  const stale = !online || Boolean(syncError);
  const completed = booking?.status === 'COMPLETED';

  const pickup = booking
    ? booking.pickup_platform
    : journey?.legs[0]?.interchange_snapshot?.platform;

  const destination = booking
    ? booking.destination_platform
    : journey?.legs[1]?.interchange_snapshot?.platform;

  const pickupCoach = booking
    ? booking.pickup_coach : journey?.legs[0]?.coach;

  const dropCoach = booking
    ? booking.destination_coach : journey?.legs[1]?.coach;

  const luggage = booking?.luggage ??
    journey?.passenger_profile.luggage;

  return (
    <div className="aj-page pa-page porter-replay-page">
      <header className="aj-header">
        <Link to="/active" aria-label="Back to journey">
          <ArrowLeft size={23}/>
        </Link>
        <h1>{booking ? 'Your assistance' : 'Porter assistance'}</h1>
        {replay && <span className="aj-tag">Demo</span>}
      </header>

      {stale && (
        <section className="aj-status aj-status-warning">
          <strong><WifiOff size={17}/> Updates interrupted</strong>
          <p>{syncError || 'You are offline. Showing last known information.'}</p>
        </section>
      )}

      {error && <p className="pa-error" role="alert">{error}</p>}
      {notice && !booking && <p className="pa-notice">{notice}</p>}

      {booking && (
        <section
          className={
            'aj-status' + (stale ? ' aj-status-warning' : '')
          }
          role="status"
        >
          <small>
            {stale ? 'Last known booking status' : 'Simulated assistance'}
          </small>

          <h2>{LABELS[stage] ?? stage}</h2>

          {lastChecked && (
            <small>
              Last checked {formatIst(
                new Date(lastChecked).toISOString(),
              )} IST
            </small>
          )}

          {completed && (
            <p>
              <CheckCircle2 size={18}/> Transfer marked complete.
            </p>
          )}
        </section>
      )}

      {booking && !completed && (
        <ReplayTrackingMap booking={booking} stale={stale}/>
      )}

      <section className="aj-card">
        <h2><MapPin size={19}/> {stationName || stationCode || 'Station'}</h2>

        <div className="porter-platform-pair">
          <div>
            <small>Pickup platform</small>
            <strong>{pickup ?? 'Unknown'}</strong>
            <small>Coach {pickupCoach ?? 'not specified'}</small>
          </div>

          <ArrowRight size={22}/>

          <div>
            <small>Connecting platform</small>
            <strong>{destination ?? 'Unknown'}</strong>
            <small>Coach {dropCoach ?? 'not specified'}</small>
          </div>
        </div>

        <div className="aj-evidence">
          <span>Luggage</span>
          <strong>{luggage ? luggage.toLowerCase() : 'Unknown'}</strong>
        </div>

        <div className="aj-evidence">
          <span>Passengers</span>
          <strong>
            {booking?.party_size ??
              journey?.passenger_profile.party_size ?? '—'}
          </strong>
        </div>

        <small>Verify actual platform announcements independently.</small>
      </section>

      {!booking && (
        <section className="aj-card">
          <h2><Luggage size={22}/> Luggage assistance</h2>

          {replay ? (
            <>
              <p>
                Experience simulated assistance from pickup
                to your connecting platform.
              </p>

              <div className="aj-evidence">
                <span>Illustrative charge</span>
                <strong>₹150</strong>
              </div>

              <small>No actual payment or porter assignment.</small>

              <button
                className="aj-primary"
                disabled={!canRequest}
                onClick={() => {
                  if (canRequest && option) onRequest(option);
                }}
              >
                <Luggage size={18}/>
                {busy ? 'Requesting…' : 'Request demo assistance'}
                <ArrowRight size={17}/>
              </button>

              {bookingCheck === 'error' && (
                <button
                  className="aj-secondary"
                  onClick={onRetryBooking}
                  disabled={!online || busy}
                >
                  Check previous booking
                </button>
              )}

              <button
                className="aj-secondary"
                disabled={!online || busy || loading}
                onClick={onRefresh}
              >
                <RefreshCw size={16}/> Refresh options
              </button>
            </>
          ) : (
            <p>
              Real porter booking is not available through FogMode.
              Ask station staff for luggage assistance and confirm
              availability and charges directly.
            </p>
          )}
        </section>
      )}

      {booking && booking.status === 'CONFIRMED' && (
        <section className="aj-card">
          <h2><ShieldCheck size={20}/> Pickup PIN</h2>

          {demoOtp && (
            <div className="porter-pin">{demoOtp}</div>
          )}

          <p>
            Normally you share this PIN with your assigned porter.
            In this replay, the simulated porter verifies pickup
            automatically.
          </p>
        </section>
      )}

      {booking && (
        <section className="aj-card">
          <h2>Assistance progress</h2>

          <ol className="porter-progress">
            {[
              ['Request accepted', true],
              [
                'Porter arrived',
                ['AT_PICKUP', 'IN_PROGRESS', 'COMPLETED'].includes(stage),
              ],
              [
                'Pickup verified',
                ['IN_PROGRESS', 'COMPLETED'].includes(stage),
              ],
              ['Assistance completed', completed],
            ].map(([label, done]) => (
              <li key={String(label)}>
                {done
                  ? <CheckCircle2 size={20}/>
                  : <Clock3 size={20}/>}
                <span>{label}</span>
              </li>
            ))}
          </ol>

          {activeBooking(booking) && operatorToken && !paused && (
            <small>
              Replay progresses automatically.
              Keep this screen open until completion.
            </small>
          )}

          {activeBooking(booking) && !operatorToken && (
            <small>
              Booking status is available, but the one-time
              replay credential is no longer in memory.
              Start a fresh guided demo to repeat the simulation.
            </small>
          )}

          {replayError && <p role="alert">{replayError}</p>}

          {paused && activeBooking(booking) && operatorToken && (
            <button
              className="aj-primary"
              disabled={!online || working}
              onClick={() => {
                setReplayError('');
                setPaused(false);
              }}
            >
              Resume simulation
            </button>
          )}

          <button
            className="aj-secondary"
            disabled={!online || working}
            onClick={() => setRefreshKey(value => value + 1)}
          >
            <RefreshCw size={16}/> Check status
          </button>

          {activeBooking(booking) && (
            <button
              className="aj-secondary"
              disabled={!online || working}
              onClick={() => void cancelAssistance()}
            >
              Cancel assistance
            </button>
          )}
        </section>
      )}

      {completed && booking && (
        <section className="aj-card porter-receipt">
          <h2><CheckCircle2 size={22}/> Assistance receipt</h2>

          <div className="aj-evidence">
            <span>Illustrative service charge</span>
            <strong>
              {booking.demo_charge_paise == null
                ? 'Not available'
                : `₹${(booking.demo_charge_paise / 100).toFixed(2)}`}
            </strong>
          </div>

          <div className="aj-evidence">
            <span>Payment collected</span>
            <strong>No</strong>
          </div>

          {booking.completed_at && (
            <small>
              Completed {formatIst(
                new Date(booking.completed_at * 1000).toISOString(),
              )} IST
            </small>
          )}

          <small>Demonstration receipt. Not a financial transaction.</small>
        </section>
      )}

      {journey && (
        <section className="aj-status aj-status-warning">
          <strong>Latest loaded connection assessment</strong>

          <div className="aj-row">
            <span>Time between trains</span>
            <strong>
              {formatSeconds(journey.assessment.available_seconds)}
            </strong>
          </div>

          <div className="aj-row">
            <span>Estimated transfer</span>
            <strong>
              {formatSeconds(journey.assessment.transfer.estimate_seconds)}
            </strong>
          </div>

          <small>
            Assistance does not guarantee you will catch the train.
            Journey monitoring continues separately.
          </small>
        </section>
      )}

      <Link to="/active" className="aj-primary">
        Continue to journey <ArrowRight size={18}/>
      </Link>

      <p className="aj-foot">
        <Info size={15}/>
        Simulated assistance only. No actual porter or payment.
      </p>
    </div>
  );
}

export function PorterStatusTile({
  journeyId,
  connected,
  active,
  replay,
}: {
  journeyId: string;
  connected: boolean;
  active: boolean;
  replay: boolean;
}) {
  const [status, setStatus] = useState('');

  useEffect(() => {
    let stopped = false;
    let inFlight = false;

    const bookingId = localStorage.getItem(
      `fogmode.porter-booking.v1.${journeyId}`,
    );

    setStatus('');

    if (!bookingId) return;

    if (!connected) {
      setStatus('Booking status unconfirmed');
      return;
    }

    async function refresh() {
      if (stopped || inFlight) return;
      inFlight = true;

      try {
        const booking = await getPorterBooking(journeyId, bookingId!);

        if (!stopped) {
          setStatus(LABELS[stageOf(booking)] ?? booking.status);
        }
      } catch {
        if (!stopped) setStatus('Booking status unconfirmed');
      } finally {
        inFlight = false;
      }
    }

    void refresh();

    const timer = window.setInterval(() => void refresh(), 5000);

    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [journeyId, connected]);

  const content = (
    <>
      <Luggage size={22}/>
      <strong>Porter assistance</strong>
      <small>
        {status || (
          replay
            ? 'Simulated luggage assistance'
            : 'Availability unconfirmed'
        )}
      </small>
    </>
  );

  return connected && (active || !!status) ? (
    <Link
      className="aj-tile"
      to="/rescue?focus=porter"
    >
      {content}
    </Link>
  ) : (
    <div className="aj-tile aj-disabled" aria-disabled="true">
      {content}
    </div>
  );
}
