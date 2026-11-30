import { Eye, EyeOff, Pause, Play } from "lucide-react";
import type { AnalyzedRoute, CorridorHeatmap, HeatmapMetric } from "../types/routing";
import {
  formatDuration,
  formatForecastOffset,
  formatLocalDateTime,
  getTruckRideState,
} from "../utils/formatters";

export type TimelineMode = "trip" | "full";

interface ForecastSliderProps {
  heatmap: CorridorHeatmap;
  activeRoute: AnalyzedRoute;
  hourValue: number;
  playing: boolean;
  visible: boolean;
  metric: HeatmapMetric;
  timelineMode: TimelineMode;
  onHourChange: (hour: number) => void;
  onTogglePlay: () => void;
  onToggleVisible: () => void;
  onMetricChange: (metric: HeatmapMetric) => void;
  onTimelineModeChange: (mode: TimelineMode) => void;
}

const METRICS: { key: HeatmapMetric; label: string }[] = [
  { key: "risk", label: "Risk" },
  { key: "wind_mph", label: "Wind" },
  { key: "rain_in_hr", label: "Rain" },
  { key: "snow_in_hr", label: "Snow" },
];

export function ForecastSlider({
  heatmap,
  activeRoute,
  hourValue,
  playing,
  visible,
  metric,
  timelineMode,
  onHourChange,
  onTogglePlay,
  onToggleVisible,
  onMetricChange,
  onTimelineModeChange,
}: ForecastSliderProps) {
  const maxForecastHour = Math.max(0, heatmap.hours.length - 1);
  const ride = getTruckRideState(activeRoute, hourValue);
  const clampedTripMax = Math.min(maxForecastHour, Math.max(0.25, ride.tripHours));
  const sliderMax = timelineMode === "trip" ? clampedTripMax : maxForecastHour;
  const sliderStep = timelineMode === "trip" ? Number((clampedTripMax / 80).toFixed(3)) : 0.25;

  const baseMs = new Date(heatmap.hours[0]).getTime();
  const currentTimestamp = Number.isNaN(baseMs)
    ? heatmap.hours[0]
    : new Date(baseMs + hourValue * 3600 * 1000).toISOString();

  const tripWindowPct =
    maxForecastHour > 0 ? Math.min(100, (ride.tripHours / maxForecastHour) * 100) : 100;

  return (
    <div className="bg-white/94 backdrop-blur-md border border-slate-200/90 rounded-2xl shadow-lg px-4 py-3 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={onTogglePlay}
            aria-label={playing ? "Pause forecast playback" : "Play forecast and truck simulation"}
            className="w-8 h-8 rounded-full bg-slate-900 hover:bg-slate-800 text-white flex items-center justify-center transition cursor-pointer shrink-0"
          >
            {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5 ml-0.5" />}
          </button>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-bold text-slate-900">
                Corridor Forecast: {formatForecastOffset(hourValue)}
              </span>
              <span className="text-[11px] text-slate-500">
                {formatLocalDateTime(currentTimestamp)}
              </span>
              <span
                className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                  ride.arrived
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-sky-100 text-sky-800"
                }`}
              >
                {ride.arrived
                  ? `Arrived (${formatForecastOffset(ride.tripHours)})`
                  : `En route ${Math.round(ride.progress * 100)}% · ${ride.currentMile.toFixed(0)} mi`}
              </span>
            </div>
            <p className="text-[10px] text-slate-500">
              {timelineMode === "trip"
                ? `Synced to ${activeRoute.name} ride (${formatDuration(activeRoute.summary.duration_seconds)})`
                : `0–${maxForecastHour}h corridor forecast · Active ride window: 0h to ${formatForecastOffset(ride.tripHours)}`}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="flex bg-slate-100 p-0.5 rounded-lg" title="Timeline range">
            <button
              type="button"
              onClick={() => onTimelineModeChange("trip")}
              className={`px-2 py-1 text-[11px] font-semibold rounded-md transition cursor-pointer ${
                timelineMode === "trip"
                  ? "bg-white text-sky-700 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Trip ({formatDuration(activeRoute.summary.duration_seconds)})
            </button>
            <button
              type="button"
              onClick={() => onTimelineModeChange("full")}
              className={`px-2 py-1 text-[11px] font-semibold rounded-md transition cursor-pointer ${
                timelineMode === "full"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              0–{maxForecastHour}h
            </button>
          </div>

          <div className="flex bg-slate-100 p-0.5 rounded-lg">
            {METRICS.map((m) => (
              <button
                key={m.key}
                type="button"
                onClick={() => onMetricChange(m.key)}
                className={`px-2 py-1 text-[11px] font-semibold rounded-md transition cursor-pointer ${
                  metric === m.key
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={onToggleVisible}
            title={visible ? "Hide weather heatmap" : "Show weather heatmap"}
            className="p-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 cursor-pointer"
          >
            {visible ? <Eye className="w-4 h-4" /> : <EyeOff className="w-4 h-4 text-slate-400" />}
          </button>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <span className="text-[11px] font-semibold text-slate-500 w-7">+0h</span>
        <div className="relative flex-1 flex items-center">
          {timelineMode === "full" && tripWindowPct < 99 && (
            <div
              aria-hidden="true"
              title={`Active trip duration: 0h to ${formatForecastOffset(ride.tripHours)}`}
              className="absolute left-0 h-1.5 rounded-l-full bg-sky-200 pointer-events-none"
              style={{ width: `${tripWindowPct}%` }}
            />
          )}
          <input
            type="range"
            min={0}
            max={sliderMax}
            step={sliderStep}
            value={Math.min(hourValue, sliderMax)}
            onChange={(e) => onHourChange(Number(e.target.value))}
            aria-label="Corridor weather forecast slider"
            className="relative w-full accent-sky-600 cursor-pointer h-2 bg-transparent"
          />
        </div>
        <span className="text-[11px] font-semibold text-slate-500 w-12 text-right">
          {timelineMode === "trip" ? formatForecastOffset(clampedTripMax) : `+${maxForecastHour}h`}
        </span>
      </div>
    </div>
  );
}
