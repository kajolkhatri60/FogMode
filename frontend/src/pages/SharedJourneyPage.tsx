import { useEffect, useState } from 'react';
import { Check, Copy, Lock, Share2, TrainFront } from 'lucide-react';
import { useJourney } from '../context/JourneyContext';
import { ApiError, createShare, getSharedJourney, revokeShare } from '../api/client';

const SHARE_ID_KEY = 'fogmode.share-id.v1';
const SHARE_URL_KEY = 'fogmode.share-url.v1';
type SharedPayload = {
  journey_id: string;
  status: string;
  data_mode: string;
  connection_station: string;
  legs: Array<{ train_number: string; from_station: string; to_station: string; scheduled_departure: string; scheduled_arrival: string; train_status?: string | null; freshness?: string | null; platform?: string | null }>;
  assessment: { risk_level: string; buffer_seconds: number | null; recommended_action: string };
};

export function SharedJourneyPage() {
  const { journeyId } = useJourney();
  const shareToken = new URLSearchParams(window.location.hash.slice(1)).get('token');
  const [shareUrl, setShareUrl] = useState(() => localStorage.getItem(SHARE_URL_KEY) ?? '');
  const [shareId, setShareId] = useState(() => localStorage.getItem(SHARE_ID_KEY) ?? '');
  const [payload, setPayload] = useState<SharedPayload | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (shareToken) {
      getSharedJourney(shareToken).then((result) => setPayload(result as unknown as SharedPayload)).catch((error: unknown) => {
        setMessage(error instanceof ApiError ? error.message : 'Could not load the shared journey.');
      });
    }
  }, [shareToken]);

  const createLink = async () => {
    if (!journeyId) return;
    setBusy(true);
    setMessage('');
    try {
      const result = await createShare(journeyId);
      const link = `${window.location.origin}/shared#token=${encodeURIComponent(result.share_token)}`;
      setShareUrl(link);
      localStorage.setItem(SHARE_URL_KEY, link);
      setShareId(result.share_id);
      localStorage.setItem(SHARE_ID_KEY, result.share_id);
    } catch (error) {
      setMessage(error instanceof ApiError ? error.message : 'Could not create a share link.');
    } finally {
      setBusy(false);
    }
  };

  const revoke = async () => {
    if (!journeyId || !shareId) return;
    setBusy(true);
    setMessage('');
    try {
      await revokeShare(journeyId, shareId);
      setShareUrl('');
      localStorage.removeItem(SHARE_URL_KEY);
      setShareId('');
      localStorage.removeItem(SHARE_ID_KEY);
      setMessage('Share access revoked.');
    } catch (error) {
      setMessage(error instanceof ApiError ? error.message : 'Could not revoke share access.');
    } finally {
      setBusy(false);
    }
  };

  const copyLink = async () => {
    if (!shareUrl) return;
    try { await navigator.clipboard.writeText(shareUrl); } catch { setMessage('Clipboard access was blocked; select and copy the link text.'); }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <span className="fm-header__eyebrow">Shared Journey · Read-Only Family Tracking</span>
          <h1>{shareToken ? 'Shared journey status' : 'Share journey status'}</h1>
          <p>Sharing is read-only and expires after six hours. Journey details use the backend assessment; train tickets and live locations are not provided.</p>
        </div>
        <span className="fm-pill fm-pill--fresh"><Lock size={11} /> READ-ONLY LINK</span>
      </div>

      {!shareToken ? (
        <div className="fm-card" style={{ marginBottom: 18 }}>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 12 }}><Share2 size={18} /><strong>Family share link</strong></div>
          {!journeyId && <p>Start tracking a journey before creating a share link.</p>}
          {journeyId && !shareUrl && <button type="button" className="button button--primary" disabled={busy} onClick={() => void createLink()}>{busy ? 'Creating…' : 'Create six-hour link'}</button>}
          {shareUrl && <>
            <code style={{ display: 'block', margin: '10px 0', fontSize: 12.5, color: '#145746', wordBreak: 'break-all' }}>{shareUrl}</code>
            <div style={{ display: 'flex', gap: 8 }}>
              <button type="button" className="button button--primary" onClick={() => void copyLink()}>{copied ? <Check size={14} /> : <Copy size={14} />}{copied ? 'Copied link' : 'Copy link'}</button>
              <button type="button" className="button button--outline" disabled={busy} onClick={() => void revoke()}>{busy ? 'Updating…' : 'Revoke access'}</button>
            </div>
          </>}
          {message && <p role="status">{message}</p>}
        </div>
      ) : (
        <div className="fm-card" aria-live="polite">
          {message && <p role="alert">{message}</p>}
          {!payload && !message && <p>Loading shared journey…</p>}
          {payload && <>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
              <span className="fm-pill">{payload.status} · {payload.data_mode}</span>
              <span className="fm-pill">Backend risk: {payload.assessment.risk_level}</span>
            </div>
            <h2 style={{ margin: '14px 0 6px' }}>Journey via {payload.connection_station}</h2>
            <p>Buffer: {payload.assessment.buffer_seconds == null ? 'Unknown' : `${Math.floor(payload.assessment.buffer_seconds / 60)} min`} · Recommendation: {payload.assessment.recommended_action.replaceAll('_', ' ')}</p>
            <div style={{ display: 'grid', gap: 10, marginTop: 16 }}>
              {payload.legs.map((leg) => <div key={`${leg.train_number}-${leg.from_station}`} className="fm-card" style={{ padding: 12 }}>
                <strong><TrainFront size={14} style={{ display: 'inline', verticalAlign: -2, marginRight: 5 }} />Train {leg.train_number}</strong>
                <div style={{ fontSize: 12.5, marginTop: 4 }}>{leg.from_station} → {leg.to_station} · Schedule {new Date(leg.scheduled_departure).toLocaleString()} – {new Date(leg.scheduled_arrival).toLocaleString()}</div>
                <div style={{ fontSize: 11.5, color: 'var(--muted)', marginTop: 3 }}>Status: {leg.train_status ?? 'Unknown'} · Freshness: {leg.freshness ?? 'Unknown'} · Platform: {leg.platform ?? 'Unknown'}</div>
              </div>)}
            </div>
          </>}
        </div>
      )}
    </div>
  );
}
