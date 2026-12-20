import { useEffect, useState } from 'react';
import { ApiError, getJourney } from '../api/client';
import type {
  JourneyResponse,
  RescueResponse,
} from '../api/types';

import {
  clearOfflineJourney,
  loadOfflineJourney,
} from './offlineJourney';

type Connection =
  | 'checking'
  | 'connected'
  | 'slow'
  | 'offline'
  | 'unavailable';

export function useJourneyMonitor(
  id: string,
  accept: (journey: JourneyResponse) => void,
) {
  const [saved, setSaved] =
    useState<JourneyResponse | null>(null);

  const [savedRescue, setSavedRescue] =
    useState<RescueResponse | null>(null);

  const [lastSync, setLastSync] =
    useState<number | null>(null);

  const [rescueSavedAt, setRescueSavedAt] =
    useState<number | null>(null);

  const [connection, setConnection] =
    useState<Connection>('checking');

  const [refreshing, setRefreshing] = useState(false);
  const [denied, setDenied] = useState(false);
  const [trigger, setTrigger] = useState(0);
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    const timer = window.setInterval(
      () => setNow(Date.now()),
      1000,
    );

    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    let controller: AbortController | null = null;
    let failures = 0;
    let fastReplay = false;
    let inFlight = false;
    let terminal = false;

    function stopTimer() {
      if (timer !== undefined) clearTimeout(timer);
    }

    function schedule() {
      stopTimer();

      if (!cancelled && !terminal && navigator.onLine) {
        timer = window.setTimeout(
          refresh,
          Math.min(
            120_000,
            (fastReplay ? 1_000 : 30_000)
              * 2 ** failures,
          ),
        );
      }
    }

    async function refresh() {
      if (
        cancelled ||
        inFlight ||
        document.hidden ||
        terminal
      ) return;

      if (!navigator.onLine) {
        setConnection('offline');
        return;
      }

      stopTimer();

      inFlight = true;
      const request = new AbortController();
      controller = request;

      setRefreshing(true);

      const slowTimer = window.setTimeout(() => {
        if (!cancelled) setConnection('slow');
      }, 2500);

      const timeout = window.setTimeout(
        () => request.abort(),
        12_000,
      );

      try {
        const journey = await getJourney(id, request.signal, true);

        if (cancelled) return;

        if (journey.journey_id !== id) {
          throw new Error('Unexpected journey.');
        }

        fastReplay =
          journey.data_mode === 'REPLAY'
          && journey.version === 1;

        accept(journey);

        setSaved(previous =>
          !previous || previous.version <= journey.version
            ? journey : previous,
        );

        setLastSync(Date.now());
        setConnection('connected');
        setDenied(false);

        failures = 0;
      } catch (error) {
        if (cancelled) return;

        if (
          error instanceof ApiError &&
          [401, 403, 404, 410].includes(error.status)
        ) {
          clearOfflineJourney();
          setSaved(null);
          setSavedRescue(null);
          setDenied(true);
          terminal = true;
        }

        failures = Math.min(2, failures + 1);

        setConnection(
          !navigator.onLine
            ? 'offline'
            : request.signal.aborted
              ? 'slow'
              : 'unavailable',
        );
      } finally {
        clearTimeout(slowTimer);
        clearTimeout(timeout);

        controller = null;
        inFlight = false;

        if (!cancelled) {
          setRefreshing(false);
          schedule();
        }
      }
    }

    void loadOfflineJourney(id).then(bundle => {
      if (cancelled || terminal || !bundle) return;

      if (bundle.journey) {
        const entry = bundle.journey;

        setSaved(previous =>
          !previous || previous.version <= entry.value.version
            ? entry.value : previous,
        );

        setLastSync(previous =>
          Math.max(previous || 0, entry.savedAt),
        );
      }

      if (bundle.rescue) {
        setSavedRescue(bundle.rescue.value);
        setRescueSavedAt(bundle.rescue.savedAt);
      }
    });

    const offline = () => {
      stopTimer();
      controller?.abort();
      setConnection('offline');
    };

    const online = () => {
      if (!inFlight) void refresh();
      else schedule();
    };

    const visible = () => {
      if (!document.hidden) void refresh();
      else stopTimer();
    };

    window.addEventListener('online', online);
    window.addEventListener('offline', offline);

    document.addEventListener(
      'visibilitychange',
      visible,
    );

    void refresh();

    return () => {
      cancelled = true;
      stopTimer();
      controller?.abort();

      window.removeEventListener('online', online);
      window.removeEventListener('offline', offline);

      document.removeEventListener(
        'visibilitychange',
        visible,
      );
    };
  }, [id, accept, trigger]);

  return {
    saved,
    savedRescue,
    lastSync,
    rescueSavedAt,
    connection,
    refreshing,
    denied,
    now,
    refresh: () => setTrigger(value => value + 1),
  };
}
