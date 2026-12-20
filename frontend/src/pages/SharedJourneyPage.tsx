import { useEffect, useState } from 'react';
import {
  Copy,
  Lock,
  RefreshCw,
  Share2,
  TrainFront,
} from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';

import {
  ApiError,
  createShare,
  getSharedJourney,
  revokeShare,
} from '../api/client';

import type { SharedJourneyResponse } from '../api/types';
import { useJourney } from '../context/JourneyContext';
import { formatIst, formatSeconds } from '../utils/format';

interface StoredShare {
  id: string;
  url: string;
  expiresAt: number;
}

function shareKey(journeyId: string): string {
  return `fogmode.family-share.v2.${journeyId}`;
}

function readShare(journeyId: string): StoredShare | null {
  try {
    const value = JSON.parse(
      localStorage.getItem(shareKey(journeyId)) ?? 'null'
    ) as StoredShare | null;

    if (
      !value
      || typeof value.id !== 'string'
      || typeof value.url !== 'string'
      || typeof value.expiresAt !== 'number'
    ) return null;

    return value;
  } catch {
    return null;
  }
}

function expiryLabel(epoch: number): string {
  return formatIst(new Date(epoch * 1000).toISOString());
}

function messageFor(error: unknown): string {
  return error instanceof Error
    ? error.message
    : 'The request could not be completed.';
}

export function SharedJourneyPage() {
  const { journeyId } = useJourney();

  if (!journeyId) {
    return (
      <div className="fm-page">
        <div className="fm-header">
          <div>
            <h1>Family sharing</h1>
            <p>Share a tracked journey with someone you trust.</p>
          </div>
        </div>

        <section className="fm-card">
          <p>Start tracking a journey before creating a private link.</p>

          <Link to="/plan" className="button button--primary">
            Plan a journey
          </Link>
        </section>
      </div>
    );
  }

  return (
    <ShareManager
      key={journeyId}
      journeyId={journeyId}
    />
  );
}

function ShareManager({ journeyId }: { journeyId: string }) {
  const [share, setShare] = useState(() => readShare(journeyId));
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [consent, setConsent] = useState(false);

  const [now, setNow] = useState(
    () => Math.floor(Date.now() / 1000)
  );

  useEffect(() => {
    const timer = window.setInterval(
      () => setNow(Math.floor(Date.now() / 1000)),
      1000,
    );

    return () => window.clearInterval(timer);
  }, []);

  const expired = share !== null && share.expiresAt <= now;

  async function create() {
    if (!consent || busy) return;

    setBusy(true);
    setMessage('');

    try {
      const result = await createShare(journeyId, 21600);

      const url = new URL('/shared', window.location.origin);

      url.hash = new URLSearchParams({
        token: result.share_token,
      }).toString();

      const next: StoredShare = {
        id: result.share_id,
        url: url.toString(),
        expiresAt: result.expires_at,
      };

      setShare(next);

      try {
        localStorage.setItem(
          shareKey(journeyId),
          JSON.stringify(next),
        );

        setMessage('Private sharing link created.');
      } catch {
        setMessage(
          'Private link created. Browser storage unavailable; '
          + 'copy the link before leaving this page.'
        );
      }
    } catch (error) {
      setMessage(messageFor(error));
    } finally {
      setBusy(false);
    }
  }

  async function revoke() {
    if (!share || busy) return;

    setBusy(true);
    setMessage('');

    try {
      await revokeShare(journeyId, share.id);

      setShare(null);

      localStorage.removeItem(shareKey(journeyId));

      setMessage('Access revoked. The link can no longer be used.');
    } catch (error) {
      setMessage(messageFor(error));
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    if (!share || expired) return;

    try {
      await navigator.clipboard.writeText(share.url);
      setMessage('Private link copied.');
    } catch {
      setMessage('Select and copy the private link manually.');
    }
  }

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <h1>Family sharing</h1>

          <p>
            Let a trusted person follow your connection status
            without giving them control of your journey.
          </p>
        </div>

        <Link to="/active" className="button button--outline">
          Back to dashboard
        </Link>
      </div>

      <section className="fm-card" style={{ marginBottom: 16 }}>
        <Lock size={24} color="#145746"/>

        <h2>Private, read-only access</h2>

        <ul style={{ lineHeight: 1.9 }}>
          <li>Expires six hours after creation.</li>
          <li>Access can be revoked by the journey owner.</li>
          <li>Shares train details and connection assessments.</li>
          <li>Does not share booking credentials or passenger profile.</li>
          <li>Does not grant control over journey monitoring.</li>
        </ul>

        <p style={{ fontSize: 13, color: 'var(--muted)' }}>
          Anyone with this link can view the shared journey
          until it expires or is revoked. Share it only with
          people you trust.
        </p>

        {(!share || expired) && (
          <>
            {expired && <p>Your previous link has expired.</p>}

            <label style={{
              display: 'flex',
              gap: 10,
              alignItems: 'flex-start',
              margin: '16px 0',
            }}>
              <input
                type="checkbox"
                checked={consent}
                onChange={(event) => setConsent(event.target.checked)}
              />

              I consent to sharing the journey status
              with recipients of this link.
            </label>

            <button
              type="button"
              className="button button--primary"
              disabled={!consent || busy}
              onClick={() => void create()}
            >
              <Share2 size={16}/>
              {busy ? 'Creating…' : 'Create private link'}
            </button>
          </>
        )}

        {share && !expired && (
          <div style={{ marginTop: 20 }}>
            <span className="fm-pill">
              Read-only link
            </span>

            <p>Expires: {expiryLabel(share.expiresAt)}</p>

            <input
              readOnly
              value={share.url}
              aria-label="Private journey sharing link"
              onFocus={(event) => event.target.select()}
              style={{
                width: '100%',
                padding: 12,
                border: '1px solid var(--line)',
                borderRadius: 8,
                margin: '10px 0',
              }}
            />

            <div style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 10,
            }}>
              <button
                type="button"
                className="button button--primary"
                disabled={busy}
                onClick={() => void copy()}
              >
                <Copy size={16}/> Copy private link
              </button>

              <button
                type="button"
                className="button button--outline"
                disabled={busy}
                onClick={() => void revoke()}
              >
                Revoke access
              </button>
            </div>
          </div>
        )}

        {message && (
          <p role="status" style={{ marginTop: 16 }}>
            {message}
          </p>
        )}
      </section>
    </div>
  );
}

export function SharedJourneyViewer() {
  const location = useLocation();

  const token = new URLSearchParams(
    location.hash.slice(1)
  ).get('token') ?? '';

  return <SharedViewer key={token} token={token}/>;
}

function SharedViewer({ token }: { token: string }) {
  const [payload, setPayload] =
    useState<SharedJourneyResponse | null>(null);

  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let stopped = false;
    let timer: number | undefined;

    async function refresh() {
      if (stopped) return;

      if (!/^[A-Za-z0-9_-]{32,256}$/.test(token)) {
        setPayload(null);
        setError('Invalid sharing link.');
        setLoading(false);
        return;
      }

      let retry = true;

      try {
        const result = await getSharedJourney(token);

        if (stopped) return;

        if (
          result.read_only !== true
          || result.expires_at <= Math.floor(Date.now() / 1000)
        ) {
          retry = false;
          setPayload(null);
          setError('This sharing link has expired.');
        } else {
          setPayload(result);
          setError('');
        }
      } catch (err) {
        if (stopped) return;

        // Do not display previously retrieved private details
        // after a failed access check.
        setPayload(null);

        if (
          err instanceof ApiError
          && [401, 403, 404, 410].includes(err.status)
        ) {
          retry = false;
          setError('This sharing link is unavailable, expired or revoked.');
        } else {
          setError(messageFor(err));
        }
      } finally {
        if (!stopped) {
          setLoading(false);

          if (retry) {
            timer = window.setTimeout(() => {
              void refresh();
            }, 30000);
          }
        }
      }
    }

    setLoading(true);
    void refresh();

    return () => {
      stopped = true;

      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
    };
  }, [token, revision]);

  return (
    <main style={{
      maxWidth: 940,
      margin: '0 auto',
      padding: '28px 20px',
    }}>
      <header style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        gap: 12,
        marginBottom: 24,
      }}>
        <h2 style={{ margin: 0 }}>FogMode</h2>

        <span className="fm-pill">
          <Lock size={13}/> Private read-only view
        </span>
      </header>

      <h1>Shared journey</h1>

      <p style={{ color: 'var(--muted)' }}>
        View available connection information.
        No journey controls or live GPS location are shared.
      </p>

      {loading && !payload && (
        <section className="fm-card" role="status">
          Retrieving shared journey…
        </section>
      )}

      {error && (
        <section className="fm-card" role="alert">
          <h2>Unable to display journey</h2>
          <p>{error}</p>

          <button
            type="button"
            className="button button--outline"
            onClick={() => setRevision((value) => value + 1)}
          >
            Try again
          </button>
        </section>
      )}

      {payload && (
        <>
          <section className="fm-card" style={{ marginBottom: 16 }}>
            <span className="fm-pill">
              {payload.data_mode === 'REPLAY'
                ? 'Replay simulation'
                : payload.data_mode === 'CACHED'
                  ? 'Cached / timetable evidence'
                  : 'Live evidence'}
            </span>

            <h2 style={{ marginTop: 14 }}>
              {payload.legs[0]?.from_station}
              {' → '}
              {payload.connection_station}
              {' → '}
              {payload.legs[1]?.to_station}
            </h2>

            <p>Journey status: <strong>{payload.status}</strong></p>

            <p>
              Connection risk:{' '}
              <strong>
                {payload.assessment.risk_level.replaceAll('_', ' ')}
              </strong>
            </p>

            <p>
              Transfer buffer:{' '}
              {formatSeconds(payload.assessment.buffer_seconds)}
            </p>

            <p>
              Recommended action:{' '}
              {payload.assessment.recommended_action.replaceAll('_', ' ')}
            </p>

            <p>
              Assessment: {formatIst(payload.assessment.evaluated_at)}
            </p>

            {payload.latest_alert && (
              <p role="status" style={{ color: '#946200' }}>
                Latest alert:{' '}
                {payload.latest_alert.type.replaceAll('_', ' ')}
                {' · '}
                {formatIst(payload.latest_alert.created_at)}
              </p>
            )}
          </section>

          <section style={{ display: 'grid', gap: 12 }}>
            {payload.legs.map((leg, index) => (
              <article
                key={`${leg.train_number}-${index}`}
                className="fm-card"
              >
                <h3>
                  <TrainFront size={18}/>
                  {' '}Train {leg.train_number}
                </h3>

                <strong>
                  {leg.from_station} → {leg.to_station}
                </strong>

                <p>
                  Scheduled departure: {formatIst(leg.scheduled_departure)}
                </p>

                <p>
                  Scheduled arrival: {formatIst(leg.scheduled_arrival)}
                </p>

                <p>
                  Station status: {leg.train_status ?? 'Unknown'}
                </p>

                <p>
                  Interchange platform: {leg.platform ?? 'Unknown'}
                </p>

                <p>
                  Evidence freshness: {leg.freshness ?? 'Unknown'}
                </p>
              </article>
            ))}
          </section>

          <section className="fm-card" style={{ marginTop: 16 }}>
            <p>Last journey update: {formatIst(payload.updated_at)}</p>

            <p>Sharing expires: {expiryLabel(payload.expires_at)}</p>

            <p style={{ fontSize: 12, color: 'var(--muted)' }}>
              Refreshes automatically every 30 seconds.
            </p>

            <button
              type="button"
              className="button button--outline"
              disabled={loading}
              onClick={() => setRevision((value) => value + 1)}
            >
              <RefreshCw size={15}/> Refresh status
            </button>
          </section>
        </>
      )}
    </main>
  );
}
