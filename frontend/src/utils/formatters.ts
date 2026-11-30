import type { AnalyzedRoute, CorridorHeatmap, HeatmapMetric, RiskSlug } from "../types/routing";

export const RISK_COLORS: Record<RiskSlug, string> = {
  low: "#10b981",
  moderate: "#f59e0b",
  high: "#f97316",
  severe: "#ef4444",
  no_travel: "#7f1d1d",
};

export const RISK_BADGE_CLASSES: Record<RiskSlug, string> = {
  low: "bg-emerald-100 text-emerald-800 border-emerald-200",
  moderate: "bg-amber-100 text-amber-800 border-amber-200",
  high: "bg-orange-100 text-orange-800 border-orange-200",
  severe: "bg-red-100 text-red-800 border-red-200",
  no_travel: "bg-rose-950 text-rose-100 border-rose-800",
};

export function riskSlugFromLabel(label: string): RiskSlug {
  const norm = label.trim().toLowerCase().replace(/\s+/g, "_");
  if (norm === "moderate" || norm === "high" || norm === "severe" || norm === "no_travel") {
    return norm;
  }
  return "low";
}

export function formatDuration(seconds: number): string {
  const totalMin = Math.round(seconds / 60);
  const hrs = Math.floor(totalMin / 60);
  const mins = totalMin % 60;
  return hrs > 0 ? `${hrs}h ${mins}m` : `${mins}m`;
}

export function formatForecastOffset(hours: number): string {
  const totalMin = Math.round(Math.max(0, hours) * 60);
  const hrs = Math.floor(totalMin / 60);
  const mins = totalMin % 60;
  return mins > 0 ? `+${hrs}h ${mins}m` : `+${hrs}h`;
}

export function formatLocalDateTime(isoUtc: string): string {
  const d = new Date(isoUtc);
  if (Number.isNaN(d.getTime())) return isoUtc;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function toLocalDateTimeInputValue(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`;
}

/** Normalize & interpolate heatmap metric values at fractional `hourValue` (0..48) for 60fps scrubbing. */
export function buildHeatmapGeoJson(
  heatmap: CorridorHeatmap,
  hourValue: number,
  metric: HeatmapMetric
): GeoJSON.FeatureCollection<GeoJSON.Point> {
  if (heatmap.frames.length === 0) return { type: "FeatureCollection", features: [] };

  const maxIdx = heatmap.frames.length - 1;
  const clamped = Math.min(maxIdx, Math.max(0, hourValue));
  const h0 = Math.floor(clamped);
  const h1 = Math.min(maxIdx, h0 + 1);
  const alpha = clamped - h0;

  const v0 = heatmap.frames[h0][metric];
  const v1 = heatmap.frames[h1][metric];

  const features: GeoJSON.Feature<GeoJSON.Point>[] = heatmap.points.map((coord, i) => {
    const a = v0[i] ?? 0;
    const b = v1[i] ?? a;
    const raw = a + (b - a) * alpha;
    let weight = raw;
    if (metric === "wind_mph") weight = Math.min(1, Math.max(0.05, raw / 55));
    else if (metric === "rain_in_hr") weight = Math.min(1, Math.max(0.05, raw / 1.0));
    else if (metric === "snow_in_hr") weight = Math.min(1, Math.max(0.05, raw / 3.0));
    return {
      type: "Feature",
      geometry: { type: "Point", coordinates: coord },
      properties: { weight, raw },
    };
  });

  return { type: "FeatureCollection", features };
}

/** Interpolate `[lon, lat]` smoothly along the route road polyline for normalized progress `[0, 1]`. */
function positionAlongPolyline(
  coords: [number, number][],
  progress: number
): [number, number] | null {
  if (coords.length === 0) return null;
  if (coords.length === 1 || progress <= 0) return coords[0];
  if (progress >= 1) return coords[coords.length - 1];

  const cum: number[] = [0];
  for (let i = 0; i < coords.length - 1; i++) {
    const dx = coords[i + 1][0] - coords[i][0];
    const dy = coords[i + 1][1] - coords[i][1];
    cum.push(cum[i] + Math.hypot(dx, dy));
  }
  const total = cum[cum.length - 1];
  if (total <= 0) return coords[0];

  const target = total * progress;
  for (let i = 0; i < cum.length - 1; i++) {
    if (target >= cum[i] && target <= cum[i + 1]) {
      const span = Math.max(1e-12, cum[i + 1] - cum[i]);
      const t = (target - cum[i]) / span;
      return [
        coords[i][0] + (coords[i + 1][0] - coords[i][0]) * t,
        coords[i][1] + (coords[i + 1][1] - coords[i][1]) * t,
      ];
    }
  }
  return coords[coords.length - 1];
}

export interface TruckRideState {
  position: [number, number] | null;
  progress: number;
  arrived: boolean;
  tripHours: number;
  currentMile: number;
}

/** Compute truck road position and ride progress at fractional forecast offset `hourValue`. */
export function getTruckRideState(route: AnalyzedRoute, hourValue: number): TruckRideState {
  const tripHours = Math.max(0.01, route.summary.duration_seconds / 3600);
  const clampedHour = Math.max(0, hourValue);
  const progress = Math.min(1, clampedHour / tripHours);
  const arrived = clampedHour >= tripHours - 1e-4;
  const currentMile = route.summary.total_miles * progress;

  let position = positionAlongPolyline(route.coordinates, progress);
  if (!position && route.checkpoints.length > 0) {
    const first = route.checkpoints[0];
    const last = route.checkpoints[route.checkpoints.length - 1];
    position = progress >= 1 ? [last.lon, last.lat] : [first.lon, first.lat];
  }

  return { position, progress, arrived, tripHours, currentMile };
}

/** Interpolate truck position along a route at `elapsedSeconds = hourValue * 3600`. */
export function truckPositionAtHour(
  route: AnalyzedRoute,
  hourValue: number
): [number, number] | null {
  return getTruckRideState(route, hourValue).position;
}

/** Build risk-colored LineString segments along route coordinates based on nearest checkpoint risk. */
export function buildRiskSegmentedRouteFeatures(
  route: AnalyzedRoute
): GeoJSON.Feature<GeoJSON.LineString>[] {
  const coords = route.coordinates;
  const cps = route.checkpoints;
  if (coords.length < 2 || cps.length === 0) return [];

  let cpIdx = 0;
  const segments: GeoJSON.Feature<GeoJSON.LineString>[] = [];
  let curSlug: RiskSlug = cps[0].risk.slug;
  let curLine: [number, number][] = [coords[0]];

  for (let i = 1; i < coords.length; i++) {
    const [lon, lat] = coords[i];
    while (cpIdx < cps.length - 1) {
      const dCur = Math.hypot(lon - cps[cpIdx].lon, lat - cps[cpIdx].lat);
      const dNext = Math.hypot(lon - cps[cpIdx + 1].lon, lat - cps[cpIdx + 1].lat);
      if (dNext <= dCur) cpIdx++;
      else break;
    }
    const nextSlug = cps[cpIdx].risk.slug;
    curLine.push(coords[i]);
    if (nextSlug !== curSlug) {
      segments.push({
        type: "Feature",
        geometry: { type: "LineString", coordinates: curLine },
        properties: { routeId: route.id, slug: curSlug, color: RISK_COLORS[curSlug] },
      });
      curSlug = nextSlug;
      curLine = [coords[i]];
    }
  }

  if (curLine.length >= 2) {
    segments.push({
      type: "Feature",
      geometry: { type: "LineString", coordinates: curLine },
      properties: { routeId: route.id, slug: curSlug, color: RISK_COLORS[curSlug] },
    });
  }
  return segments;
}
