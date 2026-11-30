export type RiskSlug = "low" | "moderate" | "high" | "severe" | "no_travel";
export type IntervalMiles = 10 | 25 | 50;
export type HeatmapMetric = "risk" | "wind_mph" | "rain_in_hr" | "snow_in_hr";

export interface GeoPlace {
  label: string;
  lon: number;
  lat: number;
}

export interface CheckpointWeather {
  wind_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
  weather_code: number;
}

export interface CheckpointRiskInfo {
  level: string;
  slug: RiskSlug;
  score: number;
  wind_risk: string;
  rain_risk: string;
  snow_risk: string;
  load_adjusted: boolean;
  reasons: string[];
}

export interface Checkpoint {
  index: number;
  lon: number;
  lat: number;
  mile_marker: number;
  segment_miles: number;
  elapsed_seconds: number;
  eta: string;
  is_origin: boolean;
  is_destination: boolean;
  weather: CheckpointWeather;
  risk: CheckpointRiskInfo;
}

export interface RouteSummary {
  total_miles: number;
  duration_seconds: number;
  eta_destination: string;
  low_miles: number;
  moderate_miles: number;
  high_miles: number;
  severe_miles: number;
  no_travel_miles: number;
  avg_risk_score: number;
  max_risk: string;
  has_no_travel: boolean;
}

export interface AnalyzedRoute {
  id: string;
  name: string;
  rank: number;
  is_recommended: boolean;
  coordinates: [number, number][];
  summary: RouteSummary;
  checkpoints: Checkpoint[];
}

export interface CorridorHeatmapFrame {
  risk: number[];
  wind_mph: number[];
  rain_in_hr: number[];
  snow_in_hr: number[];
}

export interface CorridorHeatmap {
  hours: string[];
  points: [number, number][];
  frames: CorridorHeatmapFrame[];
}

export interface AnalyzeTripResponse {
  origin: GeoPlace;
  destination: GeoPlace;
  departure_time: string;
  load_weight_lb: number;
  interval_miles: IntervalMiles;
  recommendation_status: "RECOMMENDED" | "NO_TRAVEL_ALERT";
  recommendation_reason: string;
  recommended_route_id: string;
  routes: AnalyzedRoute[];
  corridor_heatmap: CorridorHeatmap;
  meta: {
    routing_provider: string;
    weather_provider: string;
    elapsed_ms: number;
  };
}

export interface AnalyzeTripRequest {
  origin: GeoPlace;
  destination: GeoPlace;
  departure_time: string;
  load_weight_lb: number;
  interval_miles: IntervalMiles;
}
