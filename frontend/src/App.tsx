import { useEffect, useRef, useState } from "react";
import { Info, Truck } from "lucide-react";
import { analyzeTrip } from "./api/client";
import { ForecastSlider, type TimelineMode } from "./components/ForecastSlider";
import { RouteList } from "./components/RouteList";
import { RouteMap } from "./components/RouteMap";
import { RulesModal } from "./components/RulesModal";
import { TripForm } from "./components/TripForm";
import type {
  AnalyzeTripRequest,
  AnalyzeTripResponse,
  Checkpoint,
  HeatmapMetric,
} from "./types/routing";
import { RISK_COLORS } from "./utils/formatters";

const LEGEND_ITEMS = [
  { label: "Low", color: RISK_COLORS.low },
  { label: "Moderate", color: RISK_COLORS.moderate },
  { label: "High", color: RISK_COLORS.high },
  { label: "Severe", color: RISK_COLORS.severe },
  { label: "No Travel", color: RISK_COLORS.no_travel },
];

export default function App() {
  const [analysis, setAnalysis] = useState<AnalyzeTripResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string>("");
  const [focusedCheckpoint, setFocusedCheckpoint] = useState<{
    routeId: string;
    checkpoint: Checkpoint;
  } | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [hourValue, setHourValue] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [timelineMode, setTimelineMode] = useState<TimelineMode>("trip");
  const [heatmapVisible, setHeatmapVisible] = useState(true);
  const [heatmapMetric, setHeatmapMetric] = useState<HeatmapMetric>("risk");
  const [rulesOpen, setRulesOpen] = useState(false);

  const abortRef = useRef<AbortController | null>(null);

  const activeRoute = analysis
    ? (analysis.routes.find((r) => r.id === selectedRouteId) ?? analysis.routes[0])
    : null;
  const maxForecastHour = analysis ? Math.max(0, analysis.corridor_heatmap.hours.length - 1) : 48;
  const tripMaxHour = activeRoute
    ? Math.min(maxForecastHour, Math.max(0.25, activeRoute.summary.duration_seconds / 3600))
    : maxForecastHour;

  // Smooth ~20fps playback synced to the selected timeline range (Trip ride or full 0-48h)
  useEffect(() => {
    if (!playing || !analysis) return;
    const targetEnd = timelineMode === "trip" ? tripMaxHour : maxForecastHour;
    const stepPerTick = Math.max(0.02, targetEnd / 110); // ~5.5s smooth ride end-to-end

    const id = window.setInterval(() => {
      setHourValue((prev) => {
        const next = prev + stepPerTick;
        if (next >= targetEnd) {
          setPlaying(false);
          return targetEnd;
        }
        return next;
      });
    }, 50);

    return () => window.clearInterval(id);
  }, [playing, analysis, timelineMode, tripMaxHour, maxForecastHour]);

  const handleTogglePlay = () => {
    if (!analysis) return;
    if (playing) {
      setPlaying(false);
      return;
    }
    const targetEnd = timelineMode === "trip" ? tripMaxHour : maxForecastHour;
    if (hourValue >= targetEnd - 1e-3) {
      setHourValue(0);
    }
    setPlaying(true);
  };

  const handleTimelineModeChange = (mode: TimelineMode) => {
    setPlaying(false);
    setTimelineMode(mode);
    if (mode === "trip") {
      setHourValue((prev) => Math.min(prev, tripMaxHour));
    }
  };

  const handleAnalyze = async (req: AnalyzeTripRequest) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);
    setPlaying(false);
    setFocusedCheckpoint(null);

    try {
      const data = await analyzeTrip(req, controller.signal);
      setAnalysis(data);
      setSelectedRouteId(data.recommended_route_id || data.routes[0]?.id || "");
      setHourValue(0);
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setError((err as Error).message || "Unable to analyze routes.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="h-screen w-screen flex flex-col lg:flex-row overflow-hidden bg-slate-100">
      <aside className="w-full lg:w-[420px] xl:w-[440px] shrink-0 bg-white border-b lg:border-b-0 lg:border-r border-slate-200 flex flex-col max-h-[48vh] lg:max-h-full z-20">
        <header className="px-4 py-3 border-b border-slate-200 flex items-center justify-between bg-slate-900 text-white shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-sky-500 flex items-center justify-center">
              <Truck className="w-4 h-4 text-white" />
            </div>
            <div>
              <h1 className="text-sm font-bold leading-tight">Weather-Aware Truck Routing</h1>
              <p className="text-[11px] text-slate-300">
                ETA checkpoint forecasts &amp; load-adjusted safety
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setRulesOpen(true)}
            className="text-xs font-medium px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 flex items-center gap-1 cursor-pointer"
          >
            <Info className="w-3.5 h-3.5" />
            Rules
          </button>
        </header>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          <TripForm loading={loading} onSubmit={handleAnalyze} />

          {error && (
            <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
              {error}
            </div>
          )}

          {analysis && (
            <RouteList
              analysis={analysis}
              selectedRouteId={selectedRouteId}
              onSelectRoute={(id) => {
                setPlaying(false);
                setSelectedRouteId(id);
                setFocusedCheckpoint(null);
                setHourValue(0);
              }}
              onSelectCheckpoint={(routeId, cp) => {
                setPlaying(false);
                setSelectedRouteId(routeId);
                setFocusedCheckpoint({ routeId, checkpoint: cp });
                setHourValue(cp.elapsed_seconds / 3600);
              }}
            />
          )}
        </div>
      </aside>

      <main className="flex-1 relative min-h-0">
        <RouteMap
          analysis={analysis}
          selectedRouteId={selectedRouteId}
          focusedCheckpoint={focusedCheckpoint}
          hourIndex={hourValue}
          heatmapMetric={heatmapMetric}
          heatmapVisible={heatmapVisible}
          onSelectRoute={setSelectedRouteId}
        />

        <div className="absolute top-3 right-3 z-10 bg-white/92 backdrop-blur-md border border-slate-200 rounded-xl shadow-md px-3 py-2 flex flex-wrap items-center gap-2.5">
          {LEGEND_ITEMS.map((item) => (
            <div key={item.label} className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700">
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ backgroundColor: item.color }}
              />
              <span>{item.label}</span>
            </div>
          ))}
        </div>

        {!analysis && !loading && (
          <div className="absolute inset-0 pointer-events-none flex items-center justify-center p-4">
            <div className="bg-white/92 backdrop-blur-md border border-slate-200 rounded-2xl shadow-lg px-5 py-4 max-w-md text-center">
              <p className="text-sm font-bold text-slate-900">
                Ready to evaluate 3 truck corridors
              </p>
              <p className="text-xs text-slate-600 mt-1">
                Pick a preset or enter origin, destination, departure time, and load weight to compare
                ETA weather risk and the 0–48h corridor heatmap.
              </p>
            </div>
          </div>
        )}

        {analysis && activeRoute && (
          <div className="absolute bottom-4 left-4 right-4 z-10 max-w-3xl mx-auto">
            <ForecastSlider
              heatmap={analysis.corridor_heatmap}
              activeRoute={activeRoute}
              hourValue={hourValue}
              playing={playing}
              visible={heatmapVisible}
              metric={heatmapMetric}
              timelineMode={timelineMode}
              onHourChange={(h) => {
                setPlaying(false);
                setHourValue(h);
              }}
              onTogglePlay={handleTogglePlay}
              onToggleVisible={() => setHeatmapVisible((v) => !v)}
              onMetricChange={setHeatmapMetric}
              onTimelineModeChange={handleTimelineModeChange}
            />
          </div>
        )}
      </main>

      <RulesModal open={rulesOpen} onClose={() => setRulesOpen(false)} />
    </div>
  );
}
