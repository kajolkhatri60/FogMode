import { useEffect, useState } from 'react';
import {
  ArrowRight,
  Clock3,
  TrainFront,
  TriangleAlert,
} from 'lucide-react';

import type { RescueOptionResponse } from '../api/types';
import { loadStations } from '../utils/stations';
import './RescueTrainCard.css';

interface Props {
  option: RescueOptionResponse;
  replay: boolean;
  disabled: boolean;
  onSwitch: () => void;
}

function time(value: string | null) {
  if (!value) return '—';

  return new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(new Date(value));
}

function date(value: string | null) {
  if (!value) return '';

  return new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: 'numeric',
    month: 'short',
  }).format(new Date(value));
}

function duration(seconds: number) {
  const minutes = Math.floor(Math.abs(seconds) / 60);
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;

  return hours ? `${hours}h ${remainder}m` : `${minutes}m`;
}

export function RescueTrainCard({
  option,
  replay,
  disabled,
  onSwitch,
}: Props) {
  const [confirming, setConfirming] = useState(false);

  const [names, setNames] =
    useState<Record<string, string>>({});

  useEffect(() => {
    let cancelled = false;

    loadStations()
      .then(stations => {
        if (!cancelled) {
          setNames(Object.fromEntries(
            stations.map(station => [station.code, station.name])
          ));
        }
      })
      .catch(() => {});

    return () => { cancelled = true; };
  }, []);

  const selectable = replay
    ? option.feasible
    : option.selectable === true;

  const buffer = option.buffer_seconds;

  const journeySeconds =
    option.departure_at && option.arrival_at
      ? (
          new Date(option.arrival_at).getTime()
          - new Date(option.departure_at).getTime()
        ) / 1000
      : null;

  return (
    <article className="rb-train-card">

      <div className="rb-train-header">
        <strong>
          <TrainFront size={19}/>
          Train {option.train_number}
        </strong>

        <span className="rb-tag">
          {replay ? 'Simulation' : 'Scheduled'}
        </span>
      </div>

      <div className="rb-train-route">

        <div className="rb-station">
          <b>{time(option.departure_at)}</b>
          <strong>
            {names[option.departure_station]
              || option.departure_station}
          </strong>
          <small>{date(option.departure_at)} · IST</small>
        </div>

        <div className="rb-route-line">
          <small>
            {journeySeconds !== null
              ? duration(journeySeconds)
              : '—'}
          </small>
          <div><span/><span/></div>
        </div>

        <div className="rb-station rb-station-end">
          <b>{time(option.arrival_at)}</b>
          <strong>
            {names[option.arrival_station]
              || option.arrival_station}
          </strong>
          <small>{date(option.arrival_at)} · IST</small>
        </div>

      </div>

      <div className={
        'rb-buffer '
        + (buffer === null || buffer <= 0 ? 'rb-uncertain' : '')
      }>
        <Clock3 size={23}/>

        <div>
          <small>
            {buffer !== null && buffer < 0
              ? 'Estimated shortfall'
              : 'Estimated spare transfer time'}
          </small>

          <b>
            {buffer === null
              ? 'Not established'
              : `${buffer >= 0 ? '+' : '−'}${duration(buffer)}`}
          </b>
        </div>
      </div>

      {selectable && !confirming && (
        <button
          type="button"
          className="rb-switch"
          disabled={disabled}
          onClick={() => setConfirming(true)}
        >
          Switch to this train
          <ArrowRight size={18}/>
        </button>
      )}

      {selectable && confirming && (
        <div className="rb-confirm">
          <strong>
            Switch to train {option.train_number}?
          </strong>

          <p>
            {replay
              ? 'Continue this simulation with the new connecting train.'
              : 'Confirm operation and arrange a valid ticket separately. FogMode will change your monitored train only.'}
          </p>

          <button
            type="button"
            className="rb-switch"
            disabled={disabled}
            onClick={onSwitch}
          >
            {disabled ? 'Updating…' : 'Confirm switch'}
            <ArrowRight size={18}/>
          </button>

          <button
            type="button"
            className="rb-cancel"
            disabled={disabled}
            onClick={() => setConfirming(false)}
          >
            Cancel
          </button>
        </div>
      )}

      {!selectable && (
        <div className="rb-unavailable">
          <TriangleAlert size={16}/>
          Switching unavailable with current evidence.
        </div>
      )}

      {!replay && (
        <small className="rb-disclaimer">
          Live operation and tickets not verified.
          {buffer === null && ' Transfer feasibility unknown.'}
        </small>
      )}

    </article>
  );
}
