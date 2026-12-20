import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  Footprints,
  Info,
  ShieldCheck,
  TrainFront,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';

import { useJourney } from '../context/JourneyContext';
import { formatIst, formatSeconds } from '../utils/format';
import { loadStations } from '../utils/stations';

import { PassengerPreferenceSummary } from '../components/PassengerPreferences';
import './journeySetup.css';



export function JourneySetupPage() {
  const navigate = useNavigate();

  const {
    profile,
    selectedSearchCandidate,
    selectedCreationMode,
    inboundCoach,
    setInboundCoach,
    outboundCoach,
    setOutboundCoach,
    createTrackedJourney,
  } = useJourney();

  const [names, setNames] = useState<Record<string, string>>({});
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const inFlight = useRef(false);

  const isReplay = selectedCreationMode === 'REPLAY';

  useEffect(() => {
    let cancelled = false;

    loadStations()
      .then(stations => {
        if (cancelled) return;

        setNames(Object.fromEntries(
          stations.map(station => [
            station.code,
            station.name,
          ]),
        ));
      })
      .catch(() => {
        // Station codes remain available as a fallback.
      });

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    document.getElementById('setup-top')?.scrollIntoView({
      block: 'start',
    });
  }, []);

  function stationName(code: string) {
    const value = names[code] || code;

    return value.toLowerCase().replace(
      /\b[a-z]/g,
      char => char.toUpperCase(),
    );
  }

  async function startMonitoring(event: FormEvent) {
    event.preventDefault();

    if (inFlight.current || (!confirmed && !isReplay)) {
      return;
    }

    inFlight.current = true;
    setCreating(true);
    setError('');

    try {
      await createTrackedJourney();
      navigate('/active', { replace: true });
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : 'Unable to start monitoring. Please try again.',
      );
    } finally {
      inFlight.current = false;
      setCreating(false);
    }
  }

  if (!selectedSearchCandidate || !selectedCreationMode) {
    return (
      <main className="js-page">
        <section className="js-card js-empty">
          <ShieldCheck size={36} />

          <h1>Choose a journey first</h1>

          <p>
            Select a connecting journey or enter your booked trains
            before starting connection monitoring.
          </p>

          <button
            className="js-primary"
            onClick={() => navigate('/plan')}
          >
            Plan a journey <ArrowRight size={18} />
          </button>
        </section>
      </main>
    );
  }

  const [first, second] = selectedSearchCandidate.legs;

  const transferSeconds = (
    Date.parse(second.scheduled_departure)
    - Date.parse(first.scheduled_arrival)
  ) / 1000;

  return (
    <main className="js-page" id="setup-top">
      <header className="js-header">
        <button
          type="button"
          className="js-back"
          aria-label="Back to journey selection"
          disabled={creating}
          onClick={() => navigate(-1)}
        >
          <ArrowLeft size={21} />
        </button>

        <div>
          <h1>Journey setup</h1>
          <p>Prepare for your connection</p>
        </div>
      </header>

      <section className="js-card js-summary">
        <div className="js-row">
          <small>Your selected connection</small>

          {isReplay && (
            <span className="js-demo-badge">
              Simulated journey
            </span>
          )}
        </div>

        <h2>
          {stationName(first.from_station)}
          <ArrowRight size={19} />
          {stationName(second.to_station)}
        </h2>

        <p className="js-subtitle">
          Via {stationName(
            selectedSearchCandidate.connection_station
          )}
        </p>

        <div className="js-train">
          <span className="js-train-icon">
            <TrainFront size={21} />
          </span>

          <div>
            <strong>Train {first.train_number}</strong>

            <small>
              {stationName(first.from_station)}
              {' → '}
              {stationName(first.to_station)}
            </small>

            <small>
              Departs {formatIst(first.scheduled_departure)}
            </small>

            <small>
              Arrives {formatIst(first.scheduled_arrival)}
            </small>
          </div>
        </div>

        <div className="js-transfer">
          <Footprints size={22} />

          <div>
            <strong>
              {formatSeconds(transferSeconds)} connection
            </strong>

            <small>
              Change trains at{' '}
              {stationName(
                selectedSearchCandidate.connection_station
              )}
            </small>
          </div>
        </div>

        <div className="js-train">
          <span className="js-train-icon">
            <TrainFront size={21} />
          </span>

          <div>
            <strong>Train {second.train_number}</strong>

            <small>
              {stationName(second.from_station)}
              {' → '}
              {stationName(second.to_station)}
            </small>

            <small>
              Departs {formatIst(second.scheduled_departure)}
            </small>

            <small>
              Arrives {formatIst(second.scheduled_arrival)}
            </small>
          </div>
        </div>

        <p className="js-note">
          <Info size={15} />
          {isReplay
            ? 'This itinerary uses simulated railway evidence.'
            : 'Monitoring will reassess this connection using your selected travel preferences.'}
        </p>
      </section>

{isReplay && (
        <div className="js-replay-notice">
          <Info size={18} />
          This demonstration uses fixed passenger preferences
          for a reproducible scenario.
        </div>
      )}

      <form className="js-form" onSubmit={startMonitoring}>
        <PassengerPreferenceSummary profile={profile} />

        <fieldset
          className="js-card js-fieldset"
          disabled={creating || isReplay}
        >
          <h3>Coach details</h3>

          <p className="js-subtitle">
            Optional. Helps personalize navigation where coach
            position information is available.
          </p>

          <div className="js-coach-grid">
            <label>
              First train
              <input
                value={inboundCoach}
                placeholder="e.g. B2"
                maxLength={16}
                onChange={event =>
                  setInboundCoach(
                    event.target.value.toUpperCase()
                  )
                }
              />
            </label>

            <label>
              Second train
              <input
                value={outboundCoach}
                placeholder="e.g. S4"
                maxLength={16}
                onChange={event =>
                  setOutboundCoach(
                    event.target.value.toUpperCase()
                  )
                }
              />
            </label>
          </div>

          <small className="js-muted">
            Leave these empty if your coach details are unknown.
          </small>
        </fieldset>

        {!isReplay && (
          <label className="js-card js-confirm">
            <input
              type="checkbox"
              required
              checked={confirmed}
              disabled={creating}
              onChange={event =>
                setConfirmed(event.target.checked)
              }
            />

            <span>
              <strong>Confirm journey details</strong>
              <small>
                I have checked these trains and intend to travel
                on this connection.
              </small>
            </span>
          </label>
        )}

        {error && (
          <div className="js-error" role="alert">
            <strong>Unable to start monitoring</strong>
            <p>{error}</p>
          </div>
        )}

        <button
          type="submit"
          className="js-primary"
          disabled={creating || (!confirmed && !isReplay)}
        >
          <ShieldCheck size={22} />

          {creating
            ? 'Starting journey monitoring…'
            : 'Start protecting my journey'}
        </button>

        <p className="js-footer-note">
          {isReplay
            ? 'Simulated railway monitoring.'
            : 'Monitoring uses available railway evidence. Live running and service operation are not guaranteed.'}
        </p>
      </form>
    </main>
  );
}
