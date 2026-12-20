export interface RailwayStation {
  code: string;
  name: string;
  aliases: string[];
}

let cataloguePromise: Promise<RailwayStation[]> | null = null;

export function loadStations(): Promise<RailwayStation[]> {
  if (!cataloguePromise) {
    cataloguePromise = fetch(
      `${import.meta.env.BASE_URL}data/stations.json`
    )
      .then(async (response) => {
        if (!response.ok) {
          throw new Error('Station catalogue unavailable.');
        }

        const result = await response.json() as RailwayStation[];

        if (!Array.isArray(result)) {
          throw new Error('Invalid station catalogue.');
        }

        return result;
      })
      .catch((error: unknown) => {
        cataloguePromise = null;
        throw error;
      });
  }

  return cataloguePromise;
}

function normalize(value: string): string {
  return value
    .trim()
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, ' ')
    .trim();
}

export function stationLabel(station: RailwayStation): string {
  return `${station.name} (${station.code})`;
}

export function findStationSuggestions(
  stations: RailwayStation[],
  query: string,
): RailwayStation[] {
  const input = normalize(query);

  if (!input) return [];

  return stations
    .map((station) => {
      const code = normalize(station.code);

      const names = [
        station.name,
        ...station.aliases,
      ].map(normalize);

      let score = 0;

      if (code === input) score = 100;
      else if (names.includes(input)) score = 95;
      else if (names.some((name) => name.startsWith(input))) score = 80;
      else if (code.startsWith(input)) score = 70;
      else if (names.some((name) => name.includes(input))) score = 50;

      return { station, score };
    })
    .filter((item) => item.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, 10)
    .map((item) => item.station);
}

export async function resolveStation(value: string): Promise<string> {
  const input = normalize(value);
  const stations = await loadStations();

  const exactCode = stations.find(
    (station) => normalize(station.code) === input
  );

  if (exactCode) return exactCode.code;

  const matches = stations.filter((station) =>
    normalize(stationLabel(station)) === input
    || normalize(station.name) === input
    || station.aliases.some(
      (alias) => normalize(alias) === input
    )
  );

  if (matches.length === 1) return matches[0].code;

  if (matches.length > 1) {
    throw new Error(
      `Multiple stations match "${value}". Select a station code.`
    );
  }

  throw new Error(
    `Station "${value}" is outside our available timetable coverage or was not recognized. Choose a supported station from the suggestions.`
  );
}
