import type {
  JourneyResponse,
  RescueResponse,
} from '../api/types';

const OWNER = 'fogmode.owner-token.v1';
const ACTIVE = 'fogmode.active-journey-id.v1';
const KEY = 'fogmode.offline-journey.v1';

const MAX_AGE = 24 * 60 * 60 * 1000;

interface Saved<T> {
  value: T;
  savedAt: number;
}

interface Bundle {
  owner: string;
  journeyId: string;
  journey?: Saved<JourneyResponse>;
  rescue?: Saved<RescueResponse>;
}

async function scope(id: string): Promise<string | null> {
  const token = localStorage.getItem(OWNER);

  if (!token || localStorage.getItem(ACTIVE) !== id) {
    return null;
  }

  const digest = await crypto.subtle.digest(
    'SHA-256',
    new TextEncoder().encode(token),
  );

  if (
    localStorage.getItem(OWNER) !== token ||
    localStorage.getItem(ACTIVE) !== id
  ) {
    return null;
  }

  return Array.from(
    new Uint8Array(digest),
    byte => byte.toString(16).padStart(2, '0'),
  ).join('');
}

function valid<T>(
  entry: Saved<T> | undefined,
): entry is Saved<T> {
  return !!entry &&
    Number.isFinite(entry.savedAt) &&
    Date.now() >= entry.savedAt &&
    Date.now() - entry.savedAt < MAX_AGE;
}

function read(owner: string, id: string): Bundle {
  const empty = { owner, journeyId: id };

  try {
    const value = JSON.parse(
      localStorage.getItem(KEY) || 'null',
    ) as Bundle | null;

    if (
      !value ||
      value.owner !== owner ||
      value.journeyId !== id
    ) {
      return empty;
    }

    return {
      ...empty,
      journey: valid(value.journey)
        ? value.journey : undefined,
      rescue: valid(value.rescue)
        ? value.rescue : undefined,
    };
  } catch {
    return empty;
  }
}

export async function loadOfflineJourney(id: string) {
  try {
    const owner = await scope(id);
    return owner ? read(owner, id) : null;
  } catch {
    return null;
  }
}

export async function saveOfflineJourney(
  journey: JourneyResponse,
) {
  try {
    const id = journey.journey_id;
    const owner = await scope(id);

    if (!owner) return;

    const previous = read(owner, id);

    if (
      previous.journey &&
      previous.journey.value.version > journey.version
    ) {
      return;
    }

    localStorage.setItem(KEY, JSON.stringify({
      ...previous,
      journey: {
        value: journey,
        savedAt: Date.now(),
      },
    }));
  } catch {
    // Online operation remains available if storage fails.
  }
}

export async function saveOfflineRescue(
  plan: RescueResponse,
) {
  try {
    const owner = await scope(plan.journey_id);

    if (!owner) return;

    const previous = read(owner, plan.journey_id);

    if (
      previous.rescue &&
      previous.rescue.value.journey_version >
        plan.journey_version
    ) {
      return;
    }

    localStorage.setItem(KEY, JSON.stringify({
      ...previous,
      rescue: {
        value: plan,
        savedAt: Date.now(),
      },
    }));
  } catch {
    // Offline saving is best effort.
  }
}

export function clearOfflineJourney() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // Storage unavailable.
  }
}
