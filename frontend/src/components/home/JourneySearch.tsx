import {
  CalendarDays,
  Search,
} from 'lucide-react';

import { useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';

import { tomorrowIst } from '../../utils/format';
import { resolveStation } from '../../utils/stations';
import { StationField } from './StationField';

export function JourneySearch() {
  const navigate = useNavigate();

  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [date, setDate] = useState(tomorrowIst());
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!date || date < tomorrowIst()) {
      setError('Choose a travel date from tomorrow onwards.');
      return;
    }


    setError('');
    setLoading(true);

    try {
      const [origin, destination] = await Promise.all([
        resolveStation(from),
        resolveStation(to),
      ]);

      if (origin === destination) {
        throw new Error(
          'Origin and destination must differ.'
        );
      }

      navigate('/plan', {
        state: {
          from: origin,
          to: destination,
          date,
          autoSearch: true,
        },
      });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to resolve the selected stations.'
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <section
      className="journey-search"
      id="journey-search"
      aria-labelledby="journey-search-title"
    >
      <div className="journey-search__heading">
        <h2 id="journey-search-title">
          Where are you travelling?
        </h2>
      </div>


        <p className="fog-coverage-notice">
          <strong>Available timetable coverage</strong>
          Search stations from our supported dataset.
          To explore a tested journey, try Kalyan Junction (KYN)
          to Pune Junction (PUNE).
          Individual train services and operating dates may vary.
        </p>

      <form
        className="journey-search__form journey-search__form--balanced"
        onSubmit={submit}
      >
        <StationField
          label="From"
          value={from}
          onChange={setFrom}
          disabled={loading}
        />

        <StationField
          label="To"
          value={to}
          onChange={setTo}
          disabled={loading}
        />

        <label className="search-field">
          <span>Travel date</span>

          <div>
            <CalendarDays size={17}/>

            <input
              type="date"
              value={date}
              min={tomorrowIst()}
              required
              disabled={loading}
              onChange={(event) =>
                setDate(event.target.value)
              }
            />
          </div>
        </label>

        <button
          className="button button--primary"
          type="submit"
          disabled={loading}
        >
          <Search size={17}/>

          {loading ? 'Searching…' : 'Search connections'}
        </button>
      </form>

      {error && (
        <p role="alert" style={{ color: '#a62929' }}>
          {error}
        </p>
      )}

      <p className="journey-search__note">
        Explore scheduled railway connections.
        Confirm service operation and ticket availability
        before travelling.
      </p>
    </section>
  );
}
