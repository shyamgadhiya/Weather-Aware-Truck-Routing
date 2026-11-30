import { describe, expect, it } from "vitest";
import {
  buildHeatmapGeoJson,
  buildRiskSegmentedRouteFeatures,
  formatDuration,
  formatForecastOffset,
  getTruckRideState,
  truckPositionAtHour,
} from "./formatters";
import type { AnalyzedRoute, CorridorHeatmap } from "../types/routing";

const SAMPLE_ROUTE: AnalyzedRoute = {
  id: "route-1",
  name: "Route 1",
  rank: 1,
  is_recommended: true,
  coordinates: [
    [-88, 41],
    [-87.5, 41],
    [-87, 41],
  ],
  summary: {
    total_miles: 70,
    duration_seconds: 7200,
    eta_destination: "2026-11-30T14:00:00Z",
    low_miles: 35,
    moderate_miles: 0,
    high_miles: 35,
    severe_miles: 0,
    no_travel_miles: 0,
    avg_risk_score: 2.0,
    max_risk: "High",
    has_no_travel: false,
  },
  checkpoints: [
    {
      index: 0,
      lon: -88,
      lat: 41,
      mile_marker: 0,
      segment_miles: 35,
      elapsed_seconds: 0,
      eta: "2026-11-30T12:00:00Z",
      is_origin: true,
      is_destination: false,
      weather: { wind_mph: 10, rain_in_hr: 0, snow_in_hr: 0, weather_code: 0 },
      risk: {
        level: "Low",
        slug: "low",
        score: 1,
        wind_risk: "Low",
        rain_risk: "Low",
        snow_risk: "Low",
        load_adjusted: false,
        reasons: ["Clear"],
      },
    },
    {
      index: 1,
      lon: -87,
      lat: 41,
      mile_marker: 70,
      segment_miles: 35,
      elapsed_seconds: 7200,
      eta: "2026-11-30T14:00:00Z",
      is_origin: false,
      is_destination: true,
      weather: { wind_mph: 38, rain_in_hr: 0, snow_in_hr: 0, weather_code: 0 },
      risk: {
        level: "High",
        slug: "high",
        score: 3,
        wind_risk: "High",
        rain_risk: "Low",
        snow_risk: "Low",
        load_adjusted: false,
        reasons: ["Wind 38 mph -> High"],
      },
    },
  ],
};

describe("formatters & geometry helpers", () => {
  it("formats duration cleanly", () => {
    expect(formatDuration(5400)).toBe("1h 30m");
    expect(formatDuration(1800)).toBe("30m");
  });

  it("interpolates truck position along checkpoints at hour h", () => {
    expect(truckPositionAtHour(SAMPLE_ROUTE, 0)).toEqual([-88, 41]);
    expect(truckPositionAtHour(SAMPLE_ROUTE, 1)).toEqual([-87.5, 41]);
    expect(truckPositionAtHour(SAMPLE_ROUTE, 5)).toEqual([-87, 41]);
  });

  it("builds risk segmented features and normalized heatmap points", () => {
    const segs = buildRiskSegmentedRouteFeatures(SAMPLE_ROUTE);
    expect(segs.length).toBeGreaterThanOrEqual(2);

    const hm: CorridorHeatmap = {
      hours: ["2026-11-30T12:00:00Z", "2026-11-30T13:00:00Z"],
      points: [
        [-88, 41],
        [-87, 41],
      ],
      frames: [
        { risk: [0.1, 0.8], wind_mph: [10, 45], rain_in_hr: [0, 0.5], snow_in_hr: [0, 0] },
        { risk: [0.2, 1.0], wind_mph: [15, 55], rain_in_hr: [0, 1.0], snow_in_hr: [0, 0] },
      ],
    };

    const geo = buildHeatmapGeoJson(hm, 1, "wind_mph");
    expect(geo.features).toHaveLength(2);
    expect(geo.features[1].properties?.weight).toBe(1);

    const blended = buildHeatmapGeoJson(hm, 0.5, "wind_mph");
    expect(blended.features[1].properties?.raw).toBeCloseTo(50);

    const rideMid = getTruckRideState(SAMPLE_ROUTE, 1);
    expect(rideMid.arrived).toBe(false);
    expect(rideMid.progress).toBeCloseTo(0.5);
    expect(rideMid.currentMile).toBeCloseTo(35);

    const rideDone = getTruckRideState(SAMPLE_ROUTE, 2);
    expect(rideDone.arrived).toBe(true);
    expect(rideDone.progress).toBe(1);

    expect(formatForecastOffset(2.5)).toBe("+2h 30m");
  });
});
