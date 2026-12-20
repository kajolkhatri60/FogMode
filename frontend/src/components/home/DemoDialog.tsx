import {
  ArrowLeft,
  ArrowRight,
  Clock3,
  RefreshCw,
  ShieldAlert,
  X,
} from 'lucide-react';

import type { RefObject } from 'react';
import { useEffect, useState } from 'react';

import {
  getReplayScenarios,
  getReplayStep,
} from '../../api/client';

import type { ReplayStepResponse } from '../../api/types';

import {
  formatIst,
  formatSeconds,
} from '../../utils/format';

import './demo-dialog.css';

const SCENARIO_LABELS: Record<string, string> = {
  DELAY_ESCALATION: 'Incoming delay escalation',
  PLATFORM_CHANGE: 'Last-minute platform change',
  STALE_UNCERTAINTY: 'Missing or stale train evidence',
  CONNECTING_RECOVERY: 'Connecting train recovery',
  INFEASIBLE_PLAN_B: 'Missed connection and Plan B',
};

const RISK_COLORS: Record<string, string> = {
  NORMAL: '#145c46',
  CAUTION: '#946200',
  HIGH_RISK: '#b34b15',
  LIKELY_INFEASIBLE: '#a82c2c',
  UNKNOWN: '#67736d',
};

interface DemoDialogProps {
  dialogRef: RefObject<HTMLDialogElement | null>;
  active: boolean;
  onClose: () => void;
}

export function DemoDialog({
  dialogRef,
  active,
  onClose,
}: DemoDialogProps) {
  const [scenarios, setScenarios] = useState<string[]>([]);
  const [scenario, setScenario] = useState('');
  const [stepIndex, setStepIndex] = useState(0);

  const [replay, setReplay] =
    useState<ReplayStepResponse | null>(null);

  const [catalogLoading, setCatalogLoading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [catalogError, setCatalogError] = useState('');
  const [stepError, setStepError] = useState('');
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (!active) return;

    let cancelled = false;

    setCatalogLoading(true);
    setCatalogError('');
    setScenarios([]);
    setScenario('');
    setStepIndex(0);
    setReplay(null);

    getReplayScenarios()
      .then((result) => {
        if (cancelled) return;

        setScenarios(result.scenarios);
        setScenario(result.scenarios[0] ?? '');

        if (!result.scenarios.length) {
          setCatalogError('No replay scenarios are available.');
        }
      })
      .catch((error: unknown) => {
        if (cancelled) return;

        setCatalogError(
          error instanceof Error
            ? error.message
            : 'Replay scenarios could not be loaded.'
        );
      })
      .finally(() => {
        if (!cancelled) setCatalogLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [active, revision]);

  useEffect(() => {
    if (!active || !scenario) return;

    let cancelled = false;

    setLoading(true);
    setStepError('');
    setReplay(null);

    getReplayStep(scenario, stepIndex)
      .then((result) => {
        if (!cancelled) setReplay(result);
      })
      .catch((error: unknown) => {
        if (cancelled) return;

        setStepError(
          error instanceof Error
            ? error.message
            : 'This replay step could not be loaded.'
        );
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [active, scenario, stepIndex]);

  const assessment = replay?.assessment;

  return (
    <dialog
      ref={dialogRef}
      className="demo-dialog"
      aria-labelledby="demo-title"
      onClose={onClose}
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          event.currentTarget.close();
        }
      }}
    >
      <div className="demo-dialog__header">
        <span className="demo-dialog__badge">
          SIMULATED REPLAY
        </span>

        <button
          type="button"
          className="demo-dialog__close"
          aria-label="Close replay"
          onClick={() => dialogRef.current?.close()}
        >
          <X size={18}/>
        </button>
      </div>

      <h2 id="demo-title">See how FogMode thinks ahead</h2>

      <p className="demo-dialog__intro">
        Explore how changing railway conditions affect a connection.
        Each replay step is evaluated by the same backend risk engine
        used by FogMode.
      </p>

      <label
        htmlFor="replay-scenario"
        style={{ display: 'block', marginBottom: 8 }}
      >
        Choose a scenario
      </label>

      <select
        id="replay-scenario"
        value={scenario}
        disabled={catalogLoading || !scenarios.length}
        onChange={(event) => {
          setScenario(event.target.value);
          setStepIndex(0);
          setReplay(null);
          setStepError('');
        }}
        style={{
          width: '100%',
          padding: 12,
          borderRadius: 8,
          border: '1px solid var(--line)',
          marginBottom: 14,
        }}
      >
        {!scenarios.length && (
          <option value="">No scenarios loaded</option>
        )}

        {scenarios.map((item) => (
          <option key={item} value={item}>
            {SCENARIO_LABELS[item] ?? item.replaceAll('_', ' ')}
          </option>
        ))}
      </select>

      {(catalogLoading || loading) && (
        <p role="status">Evaluating replay scenario…</p>
      )}

      {(catalogError || stepError) && (
        <div role="alert" style={{ color: '#a82c2c' }}>
          <p>{catalogError || stepError}</p>

          <button
            type="button"
            className="button button--outline"
            onClick={() => setRevision((value) => value + 1)}
          >
            <RefreshCw size={14}/> Retry
          </button>
        </div>
      )}

      {replay && assessment && (
        <>
          <div className="demo-dialog__meta">
            Step {replay.step_index + 1} of {replay.total_steps}
            {' · '}
            +{replay.offset_minutes} minutes
          </div>

          <h3 style={{ margin: '12px 0' }}>{replay.label}</h3>

          <div className="demo-dialog__trip">
            <div className="demo-dialog__leg">
              <span className="demo-dialog__station-dot"/>

              <div>
                <strong>Inbound arrival</strong>
                <span>Scenario timing evidence</span>
              </div>

              <b>
                {formatIst(assessment.inbound_arrival ?? null)}
              </b>
            </div>

            <div className="demo-dialog__connector"><span/></div>

            <div className="demo-dialog__leg">
              <span className="demo-dialog__station-dot demo-dialog__station-dot--brass"/>

              <div>
                <strong>Available transfer window</strong>
                <span>Backend calculation</span>
              </div>

              <b>
                {formatSeconds(assessment.available_seconds)}
              </b>
            </div>

            <div className="demo-dialog__connector"><span/></div>

            <div className="demo-dialog__leg">
              <span className="demo-dialog__station-dot demo-dialog__station-dot--outline"/>

              <div>
                <strong>Connecting departure</strong>
                <span>Scenario timing evidence</span>
              </div>

              <b>
                {formatIst(assessment.outbound_departure ?? null)}
              </b>
            </div>
          </div>

          <div style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: 10,
            margin: '14px 0',
          }}>
            <div className="fm-card">
              <small>Required transfer</small>

              <h3>
                {formatSeconds(
                  assessment.transfer.estimate_seconds
                )}
              </h3>
            </div>

            <div className="fm-card">
              <small>Connection buffer</small>

              <h3>
                {formatSeconds(assessment.buffer_seconds)}
              </h3>
            </div>
          </div>

          <div className="demo-dialog__assessment">
            <ShieldAlert size={20}/>

            <p>
              <strong style={{
                color: RISK_COLORS[assessment.risk_level],
              }}>
                {assessment.risk_level.replaceAll('_', ' ')}
              </strong>

              <span>
                Evidence quality: {assessment.evidence_quality}
              </span>
            </p>
          </div>

          <p style={{ fontSize: 13 }}>
            Recommended action:{' '}
            <strong>
              {assessment.recommended_action.replaceAll('_', ' ')}
            </strong>
          </p>

          {replay.platform_changed && (
            <p style={{ color: '#946200', fontSize: 13 }}>
              Connecting platform changed in this simulation.
            </p>
          )}

          {replay.plan_b_recommended && (
            <p style={{ color: '#a82c2c', fontSize: 13 }}>
              Review recovery alternatives.
            </p>
          )}

          <details style={{ margin: '14px 0' }}>
            <summary>Why this assessment?</summary>

            <ul style={{ fontSize: 12, lineHeight: 1.7 }}>
              {assessment.reasons.map((reason, index) => (
                <li key={`${reason.code}-${index}`}>
                  {reason.message}
                </li>
              ))}
            </ul>
          </details>

          <div style={{
            display: 'flex',
            justifyContent: 'space-between',
            gap: 10,
            margin: '16px 0',
          }}>
            <button
              type="button"
              className="button button--outline"
              disabled={loading || replay.step_index === 0}
              onClick={() => {
                setReplay(null);
                setStepIndex((value) => value - 1);
              }}
            >
              <ArrowLeft size={15}/> Previous
            </button>

            <button
              type="button"
              className="button button--primary"
              disabled={
                loading
                || replay.step_index + 1 >= replay.total_steps
              }
              onClick={() => {
                setReplay(null);
                setStepIndex((value) => value + 1);
              }}
            >
              Next event <ArrowRight size={15}/>
            </button>
          </div>
        </>
      )}

      <div className="demo-dialog__meta">
        <Clock3 size={14}/>
        Synthetic scenario evidence · Not live railway data
      </div>

      <button
        type="button"
        className="button button--outline demo-dialog__action"
        onClick={() => dialogRef.current?.close()}
      >
        Close replay
      </button>
    </dialog>
  );
}
