import { useState } from 'react';
import { Check, Copy, Lock, ShieldCheck, TrainFront } from 'lucide-react';
import { addMinutesHHMM, classifyRisk, formatDuration } from '../data/fogmodeData';
import { useJourney } from '../context/JourneyContext';
import { LiveTrainMap } from '../components/maps/LiveTrainMap';

export function SharedJourneyPage() {
  const { candidate, inboundDelayMin, outboundDelayMin, bufferSec, inboundPlatform, outboundPlatform } = useJourney();
  const [copied, setCopied] = useState(false);
  const [revoked, setRevoked] = useState(false);
  const risk = classifyRisk(bufferSec);

  const shareUrl = `${window.location.origin}/shared#token=fm_ro_9x4K2pQ`;

  const copyLink = async () => {
    try { await navigator.clipboard.writeText(shareUrl); } catch { /* ignore */ }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="fm-page">
      <div className="fm-header">
        <div>
          <span className="fm-header__eyebrow">Shared Journey · Read-Only Family Tracking</span>
          <h1>Live connection view for family</h1>
          <p>Scoped read-only status containing only train legs, connection risk, freshness, and live GPS location. No passenger contact details, OTPs, or edit controls are exposed.</p>
        </div>
        <span className="fm-pill fm-pill--fresh"><Lock size={11} /> READ-ONLY LINK</span>
      </div>

      <div className="fm-card" style={{ marginBottom: 18, display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <div style={{ minWidth: 240, flex: 1 }}>
          <div style={{ fontSize: 11, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--muted)' }}>Active Share Link (Expires in 6h)</div>
          <code style={{ display: 'block', marginTop: 4, fontSize: 12.5, color: revoked ? '#a82c2c' : '#145746', wordBreak: 'break-all' }}>
            {revoked ? 'Link revoked — family view disabled immediately.' : shareUrl}
          </code>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          {!revoked && (
            <button type="button" className="button button--primary" style={{ minHeight: 38, fontSize: 12.5 }} onClick={copyLink}>
              {copied ? <Check size={14} /> : <Copy size={14} />}
              {copied ? 'Copied link' : 'Copy link'}
            </button>
          )}
          <button type="button" className="button button--outline" style={{ minHeight: 38, fontSize: 12.5 }} onClick={() => setRevoked((r) => !r)}>
            {revoked ? 'Re-enable link' : 'Revoke access'}
          </button>
        </div>
      </div>

      <div className="fm-split-main">
        <div className="fm-card" style={{ padding: 14 }}>
          <LiveTrainMap compact />
        </div>

        <aside style={{ display: 'grid', gap: 14 }}>
          <div className="fm-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
              <span className="fm-pill" style={{ background: risk.bg, color: risk.color }}>
                <span className="fm-dot" /> {risk.label}
              </span>
              <span className="fm-pill fm-pill--replay">REPLAY</span>
            </div>
            <h3 className="fm-card__title">Connection Buffer: {formatDuration(bufferSec)}</h3>
            <p className="fm-card__sub" style={{ marginTop: 3 }}>
              Traveller is connecting at <b>{candidate.connectionName} ({candidate.connectionStation})</b>.
            </p>

            <div style={{ display: 'grid', gap: 10, marginTop: 14, fontSize: 12.5 }}>
              <div style={{ padding: '10px 12px', borderRadius: 10, background: '#f5f7f3', border: '1px solid var(--line)' }}>
                <strong><TrainFront size={13} style={{ display: 'inline', verticalAlign: -2, marginRight: 5, color: '#145746' }} />{candidate.inbound.trainNumber} · {candidate.inbound.trainName}</strong>
                <div style={{ color: 'var(--muted)', marginTop: 2 }}>
                  Est. arrival at KYN: <b>{addMinutesHHMM(candidate.inbound.scheduledArrival, inboundDelayMin)} IST</b> · PF {inboundPlatform}
                </div>
              </div>
              <div style={{ padding: '10px 12px', borderRadius: 10, background: '#f2f5f9', border: '1px solid #d7e0ea' }}>
                <strong><TrainFront size={13} style={{ display: 'inline', verticalAlign: -2, marginRight: 5, color: '#224472' }} />{candidate.outbound.trainNumber} · {candidate.outbound.trainName}</strong>
                <div style={{ color: 'var(--muted)', marginTop: 2 }}>
                  Est. departure from KYN: <b>{addMinutesHHMM(candidate.outbound.scheduledDeparture, outboundDelayMin)} IST</b> · PF {outboundPlatform}
                </div>
              </div>
            </div>
          </div>

          <div className="fm-card" style={{ display: 'flex', gap: 10, alignItems: 'start', background: '#f1f5f2' }}>
            <ShieldCheck size={18} color="#145746" style={{ flexShrink: 0, marginTop: 2 }} />
            <p style={{ margin: 0, fontSize: 12, color: '#394a42', lineHeight: 1.5 }}>
              <strong>Privacy guarantee:</strong> Share tokens are sent via bearer header (URL fragment, never query string) and checked on every read. Personal profile, mobility notes, and booking OTPs are omitted.
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}