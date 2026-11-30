import { AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, Clock, ShieldAlert } from "lucide-react";
import { useState } from "react";
import type { AnalyzedRoute, AnalyzeTripResponse, Checkpoint } from "../types/routing";
import {
  formatDuration,
  formatLocalDateTime,
  RISK_BADGE_CLASSES,
  RISK_COLORS,
  riskSlugFromLabel,
} from "../utils/formatters";

interface RouteListProps {
  analysis: AnalyzeTripResponse;
  selectedRouteId: string;
  onSelectRoute: (routeId: string) => void;
  onSelectCheckpoint: (routeId: string, checkpoint: Checkpoint) => void;
}

function RiskDistributionBar({ route }: { route: AnalyzedRoute }) {
  const s = route.summary;
  const total = Math.max(
    0.1,
    s.low_miles + s.moderate_miles + s.high_miles + s.severe_miles + s.no_travel_miles
  );
  const slices = [
    { key: "low", miles: s.low_miles, color: RISK_COLORS.low, label: "Low" },
    { key: "moderate", miles: s.moderate_miles, color: RISK_COLORS.moderate, label: "Moderate" },
    { key: "high", miles: s.high_miles, color: RISK_COLORS.high, label: "High" },
    { key: "severe", miles: s.severe_miles, color: RISK_COLORS.severe, label: "Severe" },
    { key: "no_travel", miles: s.no_travel_miles, color: RISK_COLORS.no_travel, label: "No Travel" },
  ];

  return (
    <div className="w-full h-2 rounded-full overflow-hidden bg-slate-100 flex">
      {slices.map(
        (sl) =>
          sl.miles > 0 && (
            <div
              key={sl.key}
              style={{ width: `${(sl.miles / total) * 100}%`, backgroundColor: sl.color }}
              title={`${sl.label}: ${sl.miles.toFixed(1)} mi`}
            />
          )
      )}
    </div>
  );
}

export function RouteList({
  analysis,
  selectedRouteId,
  onSelectRoute,
  onSelectCheckpoint,
}: RouteListProps) {
  const [expandedCheckpoints, setExpandedCheckpoints] = useState(false);
  const isNoTravel = analysis.recommendation_status === "NO_TRAVEL_ALERT";
  const activeRoute =
    analysis.routes.find((r) => r.id === selectedRouteId) ?? analysis.routes[0];

  return (
    <div className="space-y-3">
      <div
        className={`rounded-xl border p-3 text-xs ${
          isNoTravel
            ? "bg-rose-50 border-rose-300 text-rose-900"
            : "bg-emerald-50 border-emerald-200 text-emerald-950"
        }`}
      >
        <div className="flex items-start gap-2">
          {isNoTravel ? (
            <ShieldAlert className="w-4 h-4 text-rose-700 shrink-0 mt-0.5" />
          ) : (
            <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0 mt-0.5" />
          )}
          <div>
            <p className="font-bold uppercase tracking-wide text-[11px]">
              {isNoTravel ? "No Travel Advisory" : "Recommended Route"}
            </p>
            <p className="mt-0.5 leading-relaxed">{analysis.recommendation_reason}</p>
          </div>
        </div>
      </div>

      <div className="space-y-2.5">
        {analysis.routes.map((route) => {
          const selected = route.id === selectedRouteId;
          const maxSlug = riskSlugFromLabel(route.summary.max_risk);
          return (
            <div
              key={route.id}
              onClick={() => onSelectRoute(route.id)}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") onSelectRoute(route.id);
              }}
              className={`rounded-xl border p-3 transition cursor-pointer ${
                selected
                  ? "border-sky-500 bg-sky-50/50 ring-2 ring-sky-500/20"
                  : "border-slate-200 bg-white hover:border-slate-300"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="text-xs font-bold px-1.5 py-0.5 rounded bg-slate-900 text-white">
                    #{route.rank}
                  </span>
                  <span className="font-semibold text-sm text-slate-900 truncate">
                    {route.name}
                  </span>
                  {route.is_recommended && (
                    <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-200">
                      Best
                    </span>
                  )}
                </div>
                <span
                  className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${RISK_BADGE_CLASSES[maxSlug]}`}
                >
                  Max: {route.summary.max_risk}
                </span>
              </div>

              <div className="mt-2 flex items-center justify-between text-xs text-slate-600">
                <span className="font-medium text-slate-800">
                  {route.summary.total_miles.toFixed(1)} mi ·{" "}
                  {formatDuration(route.summary.duration_seconds)}
                </span>
                <span className="flex items-center gap-1 text-[11px]">
                  <Clock className="w-3 h-3" />
                  ETA {formatLocalDateTime(route.summary.eta_destination)}
                </span>
              </div>

              <div className="mt-2">
                <RiskDistributionBar route={route} />
              </div>

              <div className="mt-2 grid grid-cols-4 gap-1 text-[11px] text-slate-600">
                <div>
                  <span className="text-slate-400 block text-[10px]">No Travel</span>
                  <span className={route.summary.no_travel_miles > 0 ? "font-bold text-rose-800" : ""}>
                    {route.summary.no_travel_miles.toFixed(1)} mi
                  </span>
                </div>
                <div>
                  <span className="text-slate-400 block text-[10px]">Severe</span>
                  <span className={route.summary.severe_miles > 0 ? "font-bold text-red-700" : ""}>
                    {route.summary.severe_miles.toFixed(1)} mi
                  </span>
                </div>
                <div>
                  <span className="text-slate-400 block text-[10px]">High</span>
                  <span className={route.summary.high_miles > 0 ? "font-bold text-orange-700" : ""}>
                    {route.summary.high_miles.toFixed(1)} mi
                  </span>
                </div>
                <div>
                  <span className="text-slate-400 block text-[10px]">Avg Risk</span>
                  <span className="font-semibold text-slate-800">
                    {route.summary.avg_risk_score.toFixed(2)}/5
                  </span>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {activeRoute && (
        <div className="border border-slate-200 rounded-xl bg-white overflow-hidden">
          <button
            type="button"
            onClick={() => setExpandedCheckpoints((v) => !v)}
            className="w-full px-3 py-2.5 flex items-center justify-between text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <span>
              {activeRoute.name} Checkpoints ({activeRoute.checkpoints.length} every{" "}
              {analysis.interval_miles} mi)
            </span>
            {expandedCheckpoints ? (
              <ChevronUp className="w-4 h-4" />
            ) : (
              <ChevronDown className="w-4 h-4" />
            )}
          </button>

          {expandedCheckpoints && (
            <div className="max-h-60 overflow-y-auto divide-y divide-slate-100 border-t border-slate-100">
              {activeRoute.checkpoints.map((cp) => (
                <button
                  key={cp.index}
                  type="button"
                  onClick={() => onSelectCheckpoint(activeRoute.id, cp)}
                  className="w-full text-left px-3 py-2 hover:bg-sky-50/70 transition flex items-start justify-between gap-2"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
                      <span>
                        {cp.is_origin
                          ? "Origin (0 mi)"
                          : cp.is_destination
                            ? `Dest (${cp.mile_marker.toFixed(1)} mi)`
                            : `Mile ${cp.mile_marker.toFixed(0)}`}
                      </span>
                      {cp.risk.load_adjusted && (
                        <span
                          title="Load weight escalated wind risk"
                          className="inline-flex items-center gap-0.5 text-[10px] font-bold text-amber-800 bg-amber-100 px-1.5 py-0.2 rounded"
                        >
                          <AlertTriangle className="w-2.5 h-2.5" />
                          Load
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-slate-500">
                      ETA {formatLocalDateTime(cp.eta)} · Wind {cp.weather.wind_mph} mph · Rain{" "}
                      {cp.weather.rain_in_hr.toFixed(2)} in/h · Snow{" "}
                      {cp.weather.snow_in_hr.toFixed(2)} in/h
                    </p>
                  </div>
                  <span
                    className={`shrink-0 text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                      RISK_BADGE_CLASSES[cp.risk.slug]
                    }`}
                  >
                    {cp.risk.level}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
