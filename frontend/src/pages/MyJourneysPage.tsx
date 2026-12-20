import { useEffect, useState } from 'react';
import {
  ArrowRight,
  CalendarDays,
  RefreshCw,
  TrainFront,
} from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';

import { getJourney } from '../api/client';
import type { JourneyResponse } from '../api/types';
import { useJourney } from '../context/JourneyContext';
import { readJourneyHistory } from '../utils/journeyHistory';
import { formatIst, formatSeconds } from '../utils/format';

type Filter = 'ALL' | 'ACTIVE' | 'COMPLETED' | 'CANCELLED';

interface UnavailableJourney {
  id: string;
  message: string;
}

const FILTERS: Filter[] = [
  'ALL',
  'ACTIVE',
  'COMPLETED',
  'CANCELLED',
];

const RISK_COLORS: Record<string, string> = {
  NORMAL: '#145c46',
  CAUTION: '#946200',
  HIGH_RISK: '#b34b15',
  LIKELY_INFEASIBLE: '#a82c2c',
  UNKNOWN: '#67736d',
};

export function MyJourneysPage() {
  const navigate = useNavigate();
  const { journeyId, setActiveJourney } = useJourney();

  const [journeys, setJourneys] = useState<JourneyResponse[]>([]);
  const [unavailable, setUnavailable] =
    useState<UnavailableJourney[]>([]);

  const [filter, setFilter] = useState<Filter>('ALL');
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const [limit, setLimit] = useState(10);
  const [total, setTotal] = useState(0);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      setLoading(true);
      setJourneys([]);
      setUnavailable([]);

      const ids = [...new Set([
        ...readJourneyHistory(),
        ...(journeyId ? [journeyId] : []),
      ])];

      setTotal(ids.length);

      const results: JourneyResponse[] = [];
      const failures: UnavailableJourney[] = [];

      // Fetch sequentially to avoid unnecessary request bursts.
      for (const id of ids.slice(0, limit)) {
        if (cancelled) return;

        try {
          const response = await getJourney(id);
          results.push(response);
        } catch (error) {
          failures.push({
            id,
            message: error instanceof Error
              ? error.message
              : 'Journey currently unavailable.',
          });
        }

        if (cancelled) return;

        await new Promise<void>((resolve) => {
          window.setTimeout(resolve, 300);
        });
      }

      if (cancelled) return;

      results.sort((a, b) =>
        Number(b.status === 'ACTIVE')
        - Number(a.status === 'ACTIVE')
        || Date.parse(b.created_at) - Date.parse(a.created_at)
      );

      setJourneys(results);
      setUnavailable(failures);
      setLoading(false);
    }

    void load();

    return () => {
      cancelled = true;
    };
  }, [journeyId, revision, limit]);

  const visible = journeys.filter(
    (journey) => filter === 'ALL' || journey.status === filter
  );

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <h1>My journeys</h1>
          <p>
            Your tracked connections and journey history,
            retrieved from FogMode.
          </p>
        </div>

        <Link to="/plan" className="button button--primary">
          Plan a journey <ArrowRight size={16} />
        </Link>
      </div>

      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
        gap: 12,
        marginBottom: 20,
      }}>
        {FILTERS.map((item) => (
          <div key={item} className="fm-card">
            <small>
              {item === 'ALL' ? 'Loaded journeys' : item}
            </small>

            <h2 style={{ margin: '6px 0 0' }}>
              {item === 'ALL'
                ? journeys.length
                : journeys.filter((j) => j.status === item).length}
            </h2>
          </div>
        ))}
      </div>

      <div style={{
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        justifyContent: 'space-between',
        gap: 12,
        marginBottom: 18,
      }}>
        <div style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 8,
        }}>
          {FILTERS.map((item) => (
            <button
              key={item}
              type="button"
              aria-pressed={filter === item}
              className={
                filter === item
                  ? 'button button--primary'
                  : 'button button--outline'
              }
              onClick={() => setFilter(item)}
            >
              {item === 'ALL' ? 'All journeys' : item}
            </button>
          ))}
        </div>

        <button
          type="button"
          className="button button--outline"
          disabled={loading}
          onClick={() => setRevision((value) => value + 1)}
        >
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      {loading && (
        <section className="fm-card" role="status">
          Retrieving journey records…
        </section>
      )}

      {!loading && total === 0 && (
        <section className="fm-card">
          <h2 className="fm-card__title">No journeys yet</h2>

          <p>
            Start tracking a connection and it will appear here.
          </p>

          <Link to="/plan" className="button button--primary">
            Search trains
          </Link>
        </section>
      )}

      {!loading && total > 0 && visible.length === 0 && (
        <section className="fm-card">
          No available journeys match this filter.
        </section>
      )}

      <div style={{ display: 'grid', gap: 14 }}>
        {visible.map((journey) => {
          const [inbound, outbound] = journey.legs;

          return (
            <article
              key={journey.journey_id}
              className="fm-card"
            >
              <div style={{
                display: 'flex',
                justifyContent: 'space-between',
                flexWrap: 'wrap',
                gap: 8,
              }}>
                <span className="fm-pill">
                  {journey.status}
                  {journey.journey_id === journeyId
                    ? ' · Selected'
                    : ''}
                </span>

                <span className="fm-pill">
                  {journey.data_mode === 'REPLAY'
                    ? 'Replay simulation'
                    : journey.data_mode === 'CACHED'
                      ? 'Cached / timetable'
                      : 'Live'}
                </span>
              </div>

              <h2 style={{ margin: '12px 0 6px' }}>
                {inbound.from_station}
                {' → '}
                {journey.connection_station}
                {' → '}
                {outbound.to_station}
              </h2>

              <p>
                <TrainFront size={15} />
                {' '}{inbound.train_number}
                {' → '}{outbound.train_number}
              </p>

              <p style={{ fontSize: 13 }}>
                <CalendarDays size={14} />
                {' '}
                {formatIst(inbound.scheduled_departure)}
                {' — '}
                {formatIst(outbound.scheduled_arrival)}
              </p>

              <div style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: 24,
                margin: '14px 0',
              }}>
                <div>
                  <small>Connection risk</small>
                  <div style={{
                    fontWeight: 700,
                    color: RISK_COLORS[
                      journey.assessment.risk_level
                    ] ?? '#67736d',
                  }}>
                    {journey.assessment.risk_level.replaceAll('_', ' ')}
                  </div>
                </div>

                <div>
                  <small>Transfer buffer</small>
                  <div>
                    {formatSeconds(journey.assessment.buffer_seconds)}
                  </div>
                </div>

                <div>
                  <small>Last assessment</small>
                  <div>
                    {formatIst(journey.assessment.evaluated_at)}
                  </div>
                </div>
              </div>

              <button
                type="button"
                className="button button--outline"
                onClick={() => {
                  setActiveJourney(journey);
                  navigate('/active');
                }}
              >
                View journey <ArrowRight size={15} />
              </button>
            </article>
          );
        })}
      </div>

      {unavailable.length > 0 && !loading && (
        <section className="fm-card" style={{ marginTop: 16 }}>
          <h3>Unavailable journey records</h3>

          <p>
            These records may have expired or could not be retrieved.
          </p>

          {unavailable.map((item) => (
            <p key={item.id} style={{ fontSize: 13 }}>
              {item.id.slice(0, 14)}… — {item.message}
            </p>
          ))}
        </section>
      )}

      {!loading && total > limit && (
        <button
          type="button"
          className="button button--outline"
          style={{ marginTop: 16 }}
          onClick={() => setLimit((value) => value + 10)}
        >
          Load more journeys
        </button>
      )}

      <p style={{
        fontSize: 12,
        color: 'var(--muted)',
        marginTop: 18,
      }}>
        This browser remembers your tracked journey IDs.
        Journey records are retrieved from AWS and remain subject
        to server retention policies. History is not synchronized
        between browsers.
      </p>
    </div>
  );
}
