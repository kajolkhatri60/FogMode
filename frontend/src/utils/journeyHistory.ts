const HISTORY_KEY = 'fogmode.journey-history.v1';

export function readJourneyHistory(): string[] {
  try {
    const value: unknown = JSON.parse(
      localStorage.getItem(HISTORY_KEY) ?? '[]'
    );

    if (!Array.isArray(value)) return [];

    return [...new Set(
      value.filter(
        (item): item is string =>
          typeof item === 'string'
          && /^j_[a-zA-Z0-9_-]+$/.test(item)
      )
    )];
  } catch {
    return [];
  }
}

export function rememberJourney(journeyId: string): void {
  if (!/^j_[a-zA-Z0-9_-]+$/.test(journeyId)) return;

  try {
    const current = readJourneyHistory();

    if (current.includes(journeyId)) return;

    localStorage.setItem(
      HISTORY_KEY,
      JSON.stringify([journeyId, ...current]),
    );
  } catch {
    // Journey persistence remains authoritative on AWS.
    // Browser storage may be unavailable.
  }
}
