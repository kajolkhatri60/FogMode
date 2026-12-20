import {
  Accessibility,
  Briefcase,
  Footprints,
  Users,
} from 'lucide-react';

import type { useJourney } from '../context/JourneyContext';
import '../pages/journeySetup.css';

type Profile = ReturnType<typeof useJourney>['profile'];

const MOBILITY_OPTIONS = [
  {
    value: 'STANDARD',
    title: 'Walk independently',
    description: 'Comfortable walking at a usual pace.',
  },
  {
    value: 'SLOW_WALKING',
    title: 'Need additional walking time',
    description: 'Prefer a slower pace or require more time.',
  },
  {
    value: 'WHEELCHAIR',
    title: 'Wheelchair user',
    description: 'Requires step-free access.',
  },
] as const;

const LUGGAGE_OPTIONS = [
  {
    value: 'NONE',
    title: 'No luggage',
    description: 'Travelling hands-free.',
  },
  {
    value: 'LIGHT',
    title: 'Light luggage',
    description: 'A backpack or small bag.',
  },
  {
    value: 'HEAVY',
    title: 'Heavy luggage',
    description: 'Large suitcases or multiple bags.',
  },
] as const;

const FAMILIARITY_OPTIONS = [
  { value: 'FAMILIAR', title: 'Yes' },
  { value: 'FIRST_VISIT', title: 'First visit' },
  { value: 'UNKNOWN', title: 'Unsure' },
] as const;

export function PassengerPreferences({
  profile,
  onChange,
  disabled = false,
}: {
  profile: Profile;
  onChange: (patch: Partial<Profile>) => void;
  disabled?: boolean;
}) {
  return (
        <fieldset
          className="js-card js-fieldset js-profile-controls"
          disabled={disabled}
        >
          <h3>
            <Footprints size={19} />
            How do you move around?
          </h3>

          <div className="js-options">
            {MOBILITY_OPTIONS.map(option => (
              <label
                key={option.value}
                className={`js-option ${
                  profile.mobility === option.value
                    ? 'js-option-selected'
                    : ''
                }`}
              >
                <input
                  type="radio"
                  name="mobility"
                  value={option.value}
                  checked={profile.mobility === option.value}
                  onChange={() => onChange({
                    mobility: option.value,
                    avoidStairs:
                      option.value === 'WHEELCHAIR'
                        ? true
                        : profile.avoidStairs,
                  })}
                />

                <span>
                  <strong>{option.title}</strong>
                  <small>{option.description}</small>
                </span>
              </label>
            ))}
          </div>

          <div className="js-divider" />

          <h3>
            <Briefcase size={19} />
            Luggage
          </h3>

          <div className="js-options">
            {LUGGAGE_OPTIONS.map(option => (
              <label
                key={option.value}
                className={`js-option ${
                  profile.luggage === option.value
                    ? 'js-option-selected'
                    : ''
                }`}
              >
                <input
                  type="radio"
                  name="luggage"
                  value={option.value}
                  checked={profile.luggage === option.value}
                  onChange={() => onChange({
                    luggage: option.value,
                  })}
                />

                <span>
                  <strong>{option.title}</strong>
                  <small>{option.description}</small>
                </span>
              </label>
            ))}
          </div>

          <div className="js-divider" />

          <h3>Familiar with the interchange station?</h3>

          <div className="js-segmented">
            {FAMILIARITY_OPTIONS.map(option => (
              <button
                type="button"
                key={option.value}
                aria-pressed={
                  profile.stationFamiliarity === option.value
                }
                onClick={() => onChange({
                    stationFamiliarity: option.value,
                })}
              >
                {option.title}
              </button>
            ))}
          </div>

          <div className="js-divider" />

          <label className="js-passenger-count">
            <span>
              <Users size={19} />
              Passengers
            </span>

            <select
              value={profile.partySize}
              onChange={event => onChange({
                    partySize: Number(event.target.value),
              })}
            >
              {Array.from(
                { length: 20 },
                (_, index) => index + 1,
              ).map(number => (
                <option value={number} key={number}>
                  {number}
                </option>
              ))}
            </select>
          </label>

          <div className="js-divider" />

          <label className="js-accessibility">
            <input
              type="checkbox"
              checked={
                profile.avoidStairs
                || profile.mobility === 'WHEELCHAIR'
              }
              disabled={profile.mobility === 'WHEELCHAIR'}
              onChange={event => onChange({
                    avoidStairs: event.target.checked,
              })}
            />

            <span>
              <Accessibility size={19} />
              Require a step-free transfer
            </span>
          </label>

          <small className="js-muted">
            Accessible station routes are used only where
            sufficient routing evidence is available.
          </small>
        </fieldset>
  );
}

export function PassengerPreferenceSummary({
  profile,
}: {
  profile: Profile;
}) {
  const mobility = MOBILITY_OPTIONS.find(
    item => item.value === profile.mobility
  )?.title;

  const luggage = LUGGAGE_OPTIONS.find(
    item => item.value === profile.luggage
  )?.title;

  const familiarity = FAMILIARITY_OPTIONS.find(
    item => item.value === profile.stationFamiliarity
  )?.title;

  return (
    <section className="js-card js-profile-summary">
      <h3>
        <Users size={19} />
        Your travel preferences
      </h3>

      <div className="js-profile-summary-row">
        <span>Mobility</span>
        <strong>{mobility}</strong>
      </div>

      <div className="js-profile-summary-row">
        <span>Luggage</span>
        <strong>{luggage}</strong>
      </div>

      <div className="js-profile-summary-row">
        <span>Station familiarity</span>
        <strong>{familiarity}</strong>
      </div>

      <div className="js-profile-summary-row">
        <span>Passengers</span>
        <strong>{profile.partySize}</strong>
      </div>

      <div className="js-profile-summary-row">
        <span>Step-free transfer</span>
        <strong>
          {profile.avoidStairs || profile.mobility === 'WHEELCHAIR'
            ? 'Required'
            : 'Not required'}
        </strong>
      </div>

      <small>
        Your connection assessment uses these preferences.
      </small>
    </section>
  );
}
