import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { Crosshair, Layers, Pause, Play, TrainFront } from 'lucide-react';
import { CORRIDOR_MALWA, CORRIDOR_OUTBOUND_PUNE, KYN_PLATFORM_POLYGONS, StationPoint } from '../../data/fogmodeData';
import { useJourney } from '../../context/JourneyContext';

function interpolateAlong(points: StationPoint[], progress: number): { lat: number; lng: number; nextStop: StationPoint; prevStop: StationPoint; remainingKm: number } {
  const clamped = Math.max(0, Math.min(0.9999, progress));
  const totalKm = points[points.length - 1].km - points[0].km;
  const targetKm = points[0].km + clamped * totalKm;

  let idx = 0;
  for (let i = 0; i < points.length - 1; i++) {
    if (targetKm >= points[i].km && targetKm <= points[i + 1].km) {
      idx = i;
      break;
    }
  }
  const a = points[idx];
  const b = points[idx + 1];
  const span = Math.max(0.001, b.km - a.km);
  const t = (targetKm - a.km) / span;
  const kynPoint = points.find((p) => p.code === 'KYN') ?? b;
  return {
    lat: a.lat + (b.lat - a.lat) * t,
    lng: a.lng + (b.lng - a.lng) * t,
    prevStop: a,
    nextStop: b,
    remainingKm: Math.max(0, Math.round((kynPoint.km - targetKm) * 10) / 10),
  };
}

export function LiveTrainMap({ compact = false }: { compact?: boolean }) {
  const { candidate, inboundDelayMin, trainProgress, setTrainProgress } = useJourney();
  const mapElRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const baseLayerRef = useRef<L.TileLayer | null>(null);
  const satLayerRef = useRef<L.TileLayer | null>(null);
  const railOverlayRef = useRef<L.TileLayer | null>(null);
  const inboundMarkerRef = useRef<L.Marker | null>(null);
  const outboundMarkerRef = useRef<L.Marker | null>(null);

  const [playing, setPlaying] = useState(true);
  const [speedMult, setSpeedMult] = useState<1 | 4>(1);
  const [followTrain, setFollowTrain] = useState(false);
  const [showRailLayer, setShowRailLayer] = useState(true);
  const [satellite, setSatellite] = useState(false);
  const [outboundProgress, setOutboundProgress] = useState(0.18);

  const liveInbound = useMemo(() => interpolateAlong(CORRIDOR_MALWA, trainProgress), [trainProgress]);
  const liveOutbound = useMemo(() => interpolateAlong(CORRIDOR_OUTBOUND_PUNE, outboundProgress), [outboundProgress]);

  // Smooth continuous movement like Google Maps navigation
  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => {
      setTrainProgress(trainProgress >= 0.88 ? 0.56 : trainProgress + 0.0022 * speedMult);
      setOutboundProgress((p) => (p >= 0.92 ? 0.14 : p + 0.0018 * speedMult));
    }, 350);
    return () => window.clearInterval(id);
  }, [playing, speedMult, trainProgress, setTrainProgress]);

  // Initialize Leaflet map once
  useEffect(() => {
    if (!mapElRef.current || mapRef.current) return;

    const map = L.map(mapElRef.current, {
      center: [19.36, 73.28],
      zoom: compact ? 9 : 9,
      zoomControl: true,
      scrollWheelZoom: true,
    });

    // Clean editorial CartoDB Voyager base tiles (zero API key needed)
    baseLayerRef.current = L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
      attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
      maxZoom: 19,
    }).addTo(map);
    satLayerRef.current = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
      attribution: 'Imagery &copy; Esri, Maxar, Earthstar Geographics',
      maxZoom: 19,
    });

    // Real railway track network overlay from OpenRailwayMap
    const railLayer = L.tileLayer('https://{s}.tiles.openrailwaymap.org/standard/{z}/{x}/{y}.png', {
      attribution: 'Rail tracks &copy; OpenRailwayMap',
      maxZoom: 19,
      opacity: 0.72,
    }).addTo(map);
    railOverlayRef.current = railLayer;

    // Inbound corridor line (deep forest green)
    L.polyline(
      CORRIDOR_MALWA.map((p) => [p.lat, p.lng] as [number, number]),
      { color: '#145746', weight: 4.5, opacity: 0.88 },
    ).addTo(map);

    // Outbound corridor line (dashed steel-blue)
    L.polyline(
      CORRIDOR_OUTBOUND_PUNE.map((p) => [p.lat, p.lng] as [number, number]),
      { color: '#2b558a', weight: 4, opacity: 0.8, dashArray: '8 7' },
    ).addTo(map);

    // Real station markers
    const seen = new Set<string>();
    for (const pt of [...CORRIDOR_MALWA, ...CORRIDOR_OUTBOUND_PUNE]) {
      if (seen.has(pt.code)) continue;
      seen.add(pt.code);
      const isHub = pt.code === 'KYN';
      const icon = L.divIcon({
        className: '',
        html: `<div class="station-dot-marker${isHub ? ' station-dot-marker--hub' : ''}"></div>`,
        iconSize: isHub ? [16, 16] : [11, 11],
        iconAnchor: isHub ? [8, 8] : [5.5, 5.5],
      });
      L.marker([pt.lat, pt.lng], { icon })
        .bindTooltip(`<b>${pt.code}</b> · ${pt.name}`, {
          direction: 'top',
          permanent: isHub,
          offset: [0, -8],
        })
        .addTo(map);
    }

    // Real OpenStreetMap platform footprint polygons at Kalyan Junction (visible when zoomed in!)
    for (const poly of KYN_PLATFORM_POLYGONS) {
      L.polygon(poly.coords, {
        color: '#0a2f25',
        weight: 2,
        fillColor: '#175c4b',
        fillOpacity: 0.32,
      })
        .bindTooltip(`KYN ${poly.ref} (OSM Footprint)`, { sticky: true })
        .addTo(map);
    }

    const trainSvg = `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="3" width="16" height="16" rx="2"/><path d="M4 11h16"/><path d="M12 3v8"/><path d="m8 19-2 3"/><path d="m18 22-2-3"/><path d="M8 15h.01"/><path d="M16 15h.01"/></svg>`;

    inboundMarkerRef.current = L.marker([liveInbound.lat, liveInbound.lng], {
      icon: L.divIcon({
        className: '',
        html: `<div class="train-marker-icon" title="${candidate.inbound.trainNumber}">${trainSvg}</div>`,
        iconSize: [36, 36],
        iconAnchor: [18, 18],
      }),
      zIndexOffset: 900,
    }).addTo(map);

    outboundMarkerRef.current = L.marker([liveOutbound.lat, liveOutbound.lng], {
      icon: L.divIcon({
        className: '',
        html: `<div class="train-marker-icon train-marker-icon--outbound" title="${candidate.outbound.trainNumber}">${trainSvg}</div>`,
        iconSize: [36, 36],
        iconAnchor: [18, 18],
      }),
      zIndexOffset: 800,
    }).addTo(map);

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Toggle OpenRailwayMap track layer
  useEffect(() => {
    const map = mapRef.current;
    const layer = railOverlayRef.current;
    if (!map || !layer) return;
    if (showRailLayer && !map.hasLayer(layer)) layer.addTo(map);
    if (!showRailLayer && map.hasLayer(layer)) map.removeLayer(layer);
  }, [showRailLayer]);

  useEffect(() => {
    const map = mapRef.current;
    const street = baseLayerRef.current;
    const sat = satLayerRef.current;
    if (!map || !street || !sat) return;
    if (satellite) {
      if (map.hasLayer(street)) map.removeLayer(street);
      if (!map.hasLayer(sat)) sat.addTo(map);
    } else {
      if (map.hasLayer(sat)) map.removeLayer(sat);
      if (!map.hasLayer(street)) street.addTo(map);
    }
  }, [satellite]);

  // Move live train pins smoothly
  useEffect(() => {
    if (inboundMarkerRef.current) {
      inboundMarkerRef.current.setLatLng([liveInbound.lat, liveInbound.lng]);
      inboundMarkerRef.current.bindPopup(
        `<div style="font-size:12px;line-height:1.45">
          <strong>${candidate.inbound.trainNumber} · ${candidate.inbound.trainName}</strong><br/>
          Speed: <b>84 km/h</b> · Delay: <b style="color:${inboundDelayMin > 15 ? '#b44816' : '#145c46'}">+${inboundDelayMin} min</b><br/>
          Next stop: <b>${liveInbound.nextStop.name} (${liveInbound.nextStop.code})</b><br/>
          Distance to KYN: <b>${liveInbound.remainingKm} km</b><br/>
          <span style="color:#6c7871;font-size:10.5px">REPLAY simulation along real GPS corridor</span>
        </div>`,
      );
    }
    if (outboundMarkerRef.current) {
      outboundMarkerRef.current.setLatLng([liveOutbound.lat, liveOutbound.lng]);
      outboundMarkerRef.current.bindPopup(
        `<div style="font-size:12px;line-height:1.45">
          <strong>${candidate.outbound.trainNumber} · ${candidate.outbound.trainName}</strong><br/>
          Speed: <b>72 km/h</b> · On schedule<br/>
          Next stop: <b>${liveOutbound.nextStop.name} (${liveOutbound.nextStop.code})</b><br/>
          <span style="color:#6c7871;font-size:10.5px">REPLAY simulation along real GPS corridor</span>
        </div>`,
      );
    }
    if (followTrain && mapRef.current) {
      mapRef.current.panTo([liveInbound.lat, liveInbound.lng], { animate: true, duration: 0.3 });
    }
  }, [liveInbound, liveOutbound, candidate, inboundDelayMin, followTrain]);

  const focusPreset = (preset: 'approach' | 'kyn' | 'corridor') => {
    const map = mapRef.current;
    if (!map) return;
    setFollowTrain(false);
    if (preset === 'approach') map.flyTo([liveInbound.lat, liveInbound.lng], 11, { duration: 0.8 });
    if (preset === 'kyn') map.flyTo([19.2353, 73.1303], 17, { duration: 0.9 });
    if (preset === 'corridor') map.flyTo([19.38, 73.38], 8.5, { duration: 0.8 });
  };

  return (
    <div>
      <div className="radar-map-wrap" style={compact ? { height: 290 } : undefined}>
        <div ref={mapElRef} style={{ width: '100%', height: '100%' }} />

        {!compact && (
          <div className="station-3d-hud" style={{ left: 52 }}>
            <button type="button" className={`hud-chip${followTrain ? ' hud-chip--active' : ''}`} onClick={() => setFollowTrain((v) => !v)}>
              <Crosshair size={12} style={{ display: 'inline', marginRight: 5, verticalAlign: -2 }} />
              {followTrain ? 'Following 12919' : 'Follow train'}
            </button>
            <button type="button" className="hud-chip" onClick={() => focusPreset('kyn')}>
              Zoom KYN Footprint
            </button>
            <button type="button" className={satellite ? "hud-chip hud-chip--active" : "hud-chip"} onClick={() => { const next = !satellite; setSatellite(next); if (next) mapRef.current?.flyTo([19.2353, 73.1303], 17, { duration: 1.0 }); }}>
              Satellite Aerial
            </button>
            <button type="button" className="hud-chip" onClick={() => focusPreset('corridor')}>
              Full Corridor
            </button>
            <button type="button" className={`hud-chip${showRailLayer ? ' hud-chip--active' : ''}`} onClick={() => setShowRailLayer((v) => !v)}>
              <Layers size={12} style={{ display: 'inline', marginRight: 5, verticalAlign: -2 }} />
              Rail Tracks
            </button>
          </div>
        )}

        <div className="station-3d-legend">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <span className="fm-pill fm-pill--replay"><span className="fm-dot fm-dot--pulse" /> REPLAY · Live GPS track</span>
            <span>
              <strong style={{ color: '#0a2f25' }}><TrainFront size={13} style={{ display: 'inline', verticalAlign: -2, marginRight: 4 }} />{candidate.inbound.trainNumber}</strong>{' '}
              near <b>{liveInbound.prevStop.name}</b> → <b>{liveInbound.nextStop.code}</b> ({liveInbound.remainingKm} km to KYN)
            </span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <button type="button" className="hud-chip" onClick={() => setPlaying((p) => !p)}>
              {playing ? <Pause size={12} style={{ display: 'inline', verticalAlign: -2, marginRight: 4 }} /> : <Play size={12} style={{ display: 'inline', verticalAlign: -2, marginRight: 4 }} />}
              {playing ? 'Pause' : 'Play'}
            </button>
            <button type="button" className={`hud-chip${speedMult === 4 ? ' hud-chip--active' : ''}`} onClick={() => setSpeedMult((s) => (s === 1 ? 4 : 1))}>
              {speedMult}× speed
            </button>
          </div>
        </div>
      </div>

      {!compact && (
        <div className="fm-card" style={{ marginTop: 14, padding: '14px 18px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4, flexWrap: 'wrap', gap: 8 }}>
            <strong style={{ fontSize: 13 }}>{candidate.inbound.trainNumber} {candidate.inbound.trainName} — Live Station Strip</strong>
            <span style={{ fontSize: 11.5, color: 'var(--muted)' }}>Click to scrub train position along route</span>
          </div>
          <input
            type="range"
            min={0.05}
            max={0.86}
            step={0.01}
            value={trainProgress}
            onChange={(e) => setTrainProgress(parseFloat(e.target.value))}
            aria-label="Scrub train position along route"
            style={{ width: '100%', accentColor: '#145746', margin: '4px 0 6px' }}
          />
          <div className="station-strip">
            {CORRIDOR_MALWA.map((st, idx) => {
              const frac = st.km / CORRIDOR_MALWA[CORRIDOR_MALWA.length - 1].km;
              const passed = trainProgress >= frac;
              return (
                <div key={`${st.code}-${idx}`} className={`station-stop${passed ? ' station-stop--passed' : ''}${st.code === 'KYN' ? ' station-stop--hub' : ''}`}>
                  <span className="station-stop__dot" />
                  <span className="station-stop__code">{st.code}</span>
                  <span className="station-stop__time">{st.scheduledArr ?? st.scheduledDep}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
