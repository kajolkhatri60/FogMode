import {
  useEffect,
  useId,
  useMemo,
  useState,
} from 'react';

import { MapPin } from 'lucide-react';

import {
  findStationSuggestions,
  loadStations,
  stationLabel,
} from '../../utils/stations';

import type { RailwayStation } from '../../utils/stations';

interface Props {
  name?: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  replay?: boolean;
  disabled?: boolean;
}

export function StationField({
  name,
  label,
  value,
  onChange,
  replay = false,
  disabled = false,
}: Props) {
  const inputId = useId();

  const [stations, setStations] =
    useState<RailwayStation[]>([]);

  const [loading, setLoading] = useState(!replay);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (replay) return;

    let cancelled = false;

    loadStations()
      .then(result => {
        if (cancelled) return;
        setStations(result);
        setLoading(false);
      })
      .catch(() => {
        if (cancelled) return;
        setError('Supported station catalogue unavailable.');
        setLoading(false);
      });

    return () => { cancelled = true; };
  }, [replay]);

  const suggestions = useMemo(() => {
    if (value.trim()) {
      return findStationSuggestions(stations, value);
    }

    const popular = ['KYN', 'PUNE', 'KJT', 'LNL', 'TNA'];

    const examples = popular.flatMap(code =>
      stations.filter(station => station.code === code)
    );

    return examples.length ? examples : stations.slice(0, 8);
  }, [stations, value]);

  function choose(station: RailwayStation) {
    onChange(stationLabel(station));
    setOpen(false);
  }

  return (
    <div
      className="search-field fog-station-field"
      onBlur={event => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          setOpen(false);
        }
      }}
    >
      <label htmlFor={inputId} className="fog-station-label">
        {label}
      </label>

      <div>
        <MapPin size={17} style={{ flexShrink: 0 }} />
        <input
          id={inputId}
          name={name}
          value={value}
          placeholder={replay
            ? 'Replay station code'
            : 'Search supported stations'}
          required
          disabled={disabled}
          autoComplete="off"
          maxLength={100}
          onFocus={() => setOpen(true)}
          onChange={event => {
            onChange(event.target.value);
            setOpen(true);
          }}
        />
      </div>

      {!replay && (
        <small className="fog-station-help">
          Select a station available in our timetable dataset.
        </small>
      )}

      {!replay && open && !disabled && (
        <ul className="fog-station-suggestions">
          {loading && <li>Loading supported stations…</li>}

          {!loading && !error && suggestions.length === 0 && (
            <li className="fog-no-station">
              Station not found. Try another station name or code.
            </li>
          )}

          {suggestions.map(station => (
            <li key={station.code}>
              <button
                type="button"
                onClick={() => choose(station)}
              >
                <span>{station.name}</span>
                <strong>{station.code}</strong>
              </button>
            </li>
          ))}
        </ul>
      )}

      {!replay && !value.trim() && !loading && (
        <aside className="fog-station-examples">
          <small>Try:</small>

          {stations
            .filter(station =>
              (label.toLowerCase() === 'to'
                ? ['PUNE', 'LNL']
                : ['KYN', 'KJT']
              ).includes(station.code)
            )
            .map(station => (
              <button
                type="button"
                key={station.code}
                disabled={disabled}
                onClick={() => choose(station)}
              >
                {station.code}
              </button>
            ))}
        </aside>
      )}

      {!replay && error && (
        <small role="alert">{error}</small>
      )}
    </div>
  );
}
