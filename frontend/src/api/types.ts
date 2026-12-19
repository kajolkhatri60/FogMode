export type DataMode = 'LIVE' | 'CACHED' | 'TIMETABLE' | 'REPLAY';
export type Freshness = 'FRESH' | 'STALE' | 'UNKNOWN';
export type ConnectionRisk = 'LOW' | 'MEDIUM' | 'HIGH' | 'UNKNOWN';

export interface JourneySearchParams {
  from: string;
  to: string;
  date: string;
  limit?: number;
}

export interface JourneySearchResult {
  items: Array<{
    legs: Array<{
      train_number: string;
      origin_start_date: string;
      from_station: string;
      to_station: string;
      scheduled_departure: string;
      scheduled_arrival: string;
    }>;
    connection_station: string;
    destination_arrival: string | null;
    ticket_availability: 'AVAILABLE' | 'UNAVAILABLE' | 'UNKNOWN';
    assessment: {
      risk: ConnectionRisk;
      data_mode: DataMode;
      freshness: Freshness;
      source_updated_at: string | null;
    };
  }>;
}
