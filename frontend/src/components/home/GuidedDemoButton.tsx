import { useRef, useState } from 'react';
import { PlayCircle } from 'lucide-react';
import { useNavigate } from 'react-router-dom';

import { createJourney } from '../../api/client';
import { useJourney } from '../../context/JourneyContext';

export function GuidedDemoButton() {
  const navigate = useNavigate();
  const { setActiveJourney } = useJourney();

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const requestKey = useRef<
    ReturnType<typeof crypto.randomUUID> | null
  >(null);

  const inFlight = useRef(false);

  async function start() {
    if (inFlight.current) return;

    inFlight.current = true;
    setBusy(true);
    setError('');

    try {
      requestKey.current ??= crypto.randomUUID();

      const journey = await createJourney(
        {
          legs: [
            {
              train_number: '12919',
              origin_start_date: '2026-12-17',
              from_station: 'AAA',
              to_station: 'KYN',
              coach: 'B2',
            },
            {
              train_number: '12101',
              origin_start_date: '2026-12-18',
              from_station: 'KYN',
              to_station: 'BBB',
              coach: 'B3',
            },
          ],

          connection_station: 'KYN',

          passenger_profile: {
            mobility: 'STANDARD',
            luggage: 'HEAVY',
            station_familiarity: 'FIRST_VISIT',
            party_size: 1,
            avoid_stairs: false,
          },

          data_mode: 'REPLAY',
        },
        requestKey.current,
      );

      setActiveJourney(journey);
      requestKey.current = null;

      navigate('/active');
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Could not start the guided demonstration.'
      );
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return (
    <div style={{ display: 'grid', gap: 6 }}>
      <button
        type="button"
        className="button button--outline"
        style={{
          background: '#e5f0e9',
          color: '#145646',
          borderColor: '#c6dbce',
          fontWeight: 600,
        }}
        disabled={busy}
        onClick={() => void start()}
      >
        <PlayCircle size={18}/>

        {busy
          ? 'Starting demonstration…'
          : 'Experience FogMode'}
      </button>

      <small style={{ fontSize: 11, color: 'var(--muted)' }}>
        Current-date simulation · Delay, alert and Plan B
      </small>

      {error && (
        <small role="alert" style={{ color: '#a62929' }}>
          {error}
        </small>
      )}
    </div>
  );
}
