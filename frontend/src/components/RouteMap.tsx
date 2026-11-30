import { useEffect, useRef } from "react";
import maplibregl from "maplibre-gl";
import type {
  AnalyzedRoute,
  AnalyzeTripResponse,
  Checkpoint,
  HeatmapMetric,
} from "../types/routing";
import {
  buildHeatmapGeoJson,
  buildRiskSegmentedRouteFeatures,
  formatLocalDateTime,
  getTruckRideState,
  RISK_COLORS,
} from "../utils/formatters";

interface RouteMapProps {
  analysis: AnalyzeTripResponse | null;
  selectedRouteId: string;
  focusedCheckpoint: { routeId: string; checkpoint: Checkpoint } | null;
  hourIndex: number;
  heatmapMetric: HeatmapMetric;
  heatmapVisible: boolean;
  onSelectRoute: (routeId: string) => void;
}

const DEFAULT_STYLE =
  (import.meta.env.VITE_MAP_STYLE_URL as string | undefined) ||
  "https://basemaps.cartocdn.com/gl/voyager-gl-style/style.json";

const EMPTY_FC: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function renderPopupHtml(routeName: string, cp: Checkpoint): string {
  const color = RISK_COLORS[cp.risk.slug];
  const title = cp.is_origin
    ? "Origin (0 mi)"
    : cp.is_destination
      ? `Destination (${cp.mile_marker.toFixed(1)} mi)`
      : `Mile ${cp.mile_marker.toFixed(1)}`;
  const reasonsHtml = cp.risk.reasons
    .map((r) => `<li style="margin-top:2px;">• ${escapeHtml(r)}</li>`)
    .join("");
  const loadPill = cp.risk.load_adjusted
    ? `<span style="background:#fef3c7;color:#92400e;border:1px solid #fcd34d;font-size:10px;font-weight:700;padding:1px 6px;border-radius:999px;">Load Rule</span>`
    : "";

  return `
    <div style="font-family:system-ui,-apple-system,sans-serif;min-width:235px;max-width:280px;background:#fff;color:#0f172a;">
      <div style="padding:8px 10px;border-bottom:1px solid #e2e8f0;display:flex;align-items:center;justify-content:space-between;gap:8px;">
        <div>
          <div style="font-size:11px;color:#64748b;font-weight:600;">${escapeHtml(routeName)}</div>
          <div style="font-size:13px;font-weight:700;">${escapeHtml(title)}</div>
        </div>
        <span style="background:${color};color:#fff;font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;">
          ${escapeHtml(cp.risk.level)}
        </span>
      </div>
      <div style="padding:8px 10px;font-size:12px;line-height:1.45;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
          <span style="color:#475569;">ETA: <strong>${escapeHtml(formatLocalDateTime(cp.eta))}</strong></span>
          ${loadPill}
        </div>
        <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:4px;background:#f8fafc;padding:6px;border-radius:6px;text-align:center;margin-bottom:6px;">
          <div><div style="font-size:10px;color:#64748b;">Wind</div><strong>${cp.weather.wind_mph} mph</strong></div>
          <div><div style="font-size:10px;color:#64748b;">Rain</div><strong>${cp.weather.rain_in_hr.toFixed(2)} in/h</strong></div>
          <div><div style="font-size:10px;color:#64748b;">Snow</div><strong>${cp.weather.snow_in_hr.toFixed(2)} in/h</strong></div>
        </div>
        <ul style="list-style:none;margin:0;padding:0;font-size:11px;color:#334155;">
          ${reasonsHtml}
        </ul>
      </div>
    </div>
  `;
}

function createPinElement(label: string, bg: string): HTMLElement {
  const el = document.createElement("div");
  el.style.cssText = `
    width:26px;height:26px;border-radius:9999px;background:${bg};color:#fff;
    font-weight:800;font-size:12px;display:flex;align-items:center;justify-content:center;
    border:2px solid #fff;box-shadow:0 2px 8px rgba(15,23,42,0.35);
  `;
  el.textContent = label;
  return el;
}

function updateTruckElementState(el: HTMLElement, arrived: boolean): void {
  el.style.background = arrived ? "#059669" : "#0284c7";
  el.style.boxShadow = arrived
    ? "0 0 0 4px rgba(5,150,105,0.28),0 3px 10px rgba(15,23,42,0.35)"
    : "0 0 0 4px rgba(2,132,199,0.28),0 3px 10px rgba(15,23,42,0.35)";
  el.title = arrived
    ? "Truck arrived at destination"
    : "Predicted truck position at forecast hour";
}

function createTruckElement(): HTMLElement {
  const el = document.createElement("div");
  el.style.cssText = `
    width:28px;height:28px;border-radius:9999px;background:#0284c7;color:#fff;
    font-size:14px;display:flex;align-items:center;justify-content:center;
    border:2.5px solid #fff;box-shadow:0 0 0 4px rgba(2,132,199,0.28),0 3px 10px rgba(15,23,42,0.35);
    transition:background-color 180ms ease;
  `;
  el.innerHTML = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18H9"/><path d="M19 18h2a1 1 0 0 0 1-1v-3.65a1 1 0 0 0-.22-.624l-3.48-4.35A1 1 0 0 0 17.52 8H14"/><circle cx="17" cy="18" r="2"/><circle cx="7" cy="18" r="2"/></svg>`;
  updateTruckElementState(el, false);
  return el;
}

export function RouteMap({
  analysis,
  selectedRouteId,
  focusedCheckpoint,
  hourIndex,
  heatmapMetric,
  heatmapVisible,
  onSelectRoute,
}: RouteMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const loadedRef = useRef(false);
  const popupRef = useRef<maplibregl.Popup | null>(null);
  const originMarkerRef = useRef<maplibregl.Marker | null>(null);
  const destMarkerRef = useRef<maplibregl.Marker | null>(null);
  const truckMarkerRef = useRef<maplibregl.Marker | null>(null);
  const onSelectRouteRef = useRef(onSelectRoute);
  const analysisRef = useRef<AnalyzeTripResponse | null>(analysis);
  const rafRef = useRef<number | null>(null);

  onSelectRouteRef.current = onSelectRoute;
  analysisRef.current = analysis;

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: DEFAULT_STYLE,
      center: [-96.5, 39.5],
      zoom: 4,
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");

    map.on("load", () => {
      loadedRef.current = true;

      map.addSource("corridor-heatmap", { type: "geojson", data: EMPTY_FC });
      map.addLayer({
        id: "corridor-heatmap-layer",
        type: "heatmap",
        source: "corridor-heatmap",
        paint: {
          "heatmap-weight": ["interpolate", ["linear"], ["get", "weight"], 0, 0.05, 1, 1],
          "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 3, 0.9, 8, 1.5],
          "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 3, 24, 6, 46, 9, 72],
          "heatmap-opacity": 0.62,
          "heatmap-color": [
            "interpolate",
            ["linear"],
            ["heatmap-density"],
            0,
            "rgba(16, 185, 129, 0)",
            0.2,
            "rgba(16, 185, 129, 0.45)",
            0.42,
            "rgba(245, 158, 11, 0.68)",
            0.65,
            "rgba(249, 115, 22, 0.8)",
            0.85,
            "rgba(239, 68, 68, 0.88)",
            1.0,
            "rgba(127, 29, 29, 0.94)",
          ],
        },
      });

      map.addSource("alt-routes", { type: "geojson", data: EMPTY_FC });
      map.addLayer({
        id: "alt-routes-line",
        type: "line",
        source: "alt-routes",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": "#64748b",
          "line-width": 4,
          "line-opacity": 0.65,
          "line-dasharray": [2, 1.5],
        },
      });

      map.addSource("active-route", { type: "geojson", data: EMPTY_FC });
      map.addLayer({
        id: "active-route-casing",
        type: "line",
        source: "active-route",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#0f172a", "line-width": 8, "line-opacity": 0.85 },
      });
      map.addLayer({
        id: "active-route-line",
        type: "line",
        source: "active-route",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": ["get", "color"], "line-width": 4.8 },
      });

      map.addSource("checkpoints", { type: "geojson", data: EMPTY_FC });
      map.addLayer({
        id: "checkpoints-circle",
        type: "circle",
        source: "checkpoints",
        paint: {
          "circle-radius": [
            "interpolate",
            ["linear"],
            ["zoom"],
            4,
            ["case", ["get", "isActive"], 3.2, 0],
            7,
            ["case", ["get", "isActive"], 5, 2.5],
            10,
            ["case", ["get", "isActive"], 6.5, 4],
          ],
          "circle-color": ["get", "color"],
          "circle-opacity": ["case", ["get", "isActive"], 0.95, 0.45],
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": ["case", ["get", "isActive"], 1.6, 0.8],
        },
      });

      map.on("click", "alt-routes-line", (e) => {
        const routeId = e.features?.[0]?.properties?.routeId as string | undefined;
        if (routeId) onSelectRouteRef.current(routeId);
      });
      map.on("mouseenter", "alt-routes-line", () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "alt-routes-line", () => {
        map.getCanvas().style.cursor = "";
      });

      map.on("click", "checkpoints-circle", (e) => {
        const props = e.features?.[0]?.properties;
        const current = analysisRef.current;
        if (!props || !current) return;
        const route = current.routes.find((r) => r.id === props.routeId);
        const cp = route?.checkpoints.find((c) => c.index === Number(props.cpIndex));
        if (!route || !cp) return;

        onSelectRouteRef.current(route.id);
        popupRef.current?.remove();
        popupRef.current = new maplibregl.Popup({ offset: 12, maxWidth: "300px" })
          .setLngLat([cp.lon, cp.lat])
          .setHTML(renderPopupHtml(route.name, cp))
          .addTo(map);
      });
      map.on("mouseenter", "checkpoints-circle", () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "checkpoints-circle", () => {
        map.getCanvas().style.cursor = "";
      });
    });

    mapRef.current = map;

    const resizeObserver = new ResizeObserver(() => {
      map.resize();
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      popupRef.current?.remove();
      originMarkerRef.current?.remove();
      destMarkerRef.current?.remove();
      truckMarkerRef.current?.remove();
      map.remove();
      mapRef.current = null;
      loadedRef.current = false;
    };
  }, []);

  // Sync routes, checkpoints, endpoints, and fit map bounds when trip or active route changes
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const syncGeometry = () => {
      if (!loadedRef.current) return;
      const altSource = map.getSource("alt-routes") as maplibregl.GeoJSONSource | undefined;
      const activeSource = map.getSource("active-route") as maplibregl.GeoJSONSource | undefined;
      const cpSource = map.getSource("checkpoints") as maplibregl.GeoJSONSource | undefined;
      if (!altSource || !activeSource || !cpSource) return;

      if (!analysis) {
        altSource.setData(EMPTY_FC);
        activeSource.setData(EMPTY_FC);
        cpSource.setData(EMPTY_FC);
        originMarkerRef.current?.remove();
        destMarkerRef.current?.remove();
        truckMarkerRef.current?.remove();
        return;
      }

      const activeRoute: AnalyzedRoute =
        analysis.routes.find((r) => r.id === selectedRouteId) ?? analysis.routes[0];

      const altFeatures: GeoJSON.Feature<GeoJSON.LineString>[] = analysis.routes
        .filter((r) => r.id !== activeRoute.id)
        .map((r) => ({
          type: "Feature",
          geometry: { type: "LineString", coordinates: r.coordinates },
          properties: { routeId: r.id },
        }));
      altSource.setData({ type: "FeatureCollection", features: altFeatures });

      const activeFeatures = buildRiskSegmentedRouteFeatures(activeRoute);
      activeSource.setData({ type: "FeatureCollection", features: activeFeatures });

      const cpFeatures: GeoJSON.Feature<GeoJSON.Point>[] = analysis.routes.flatMap((r) =>
        r.checkpoints.map((cp) => ({
          type: "Feature",
          geometry: { type: "Point", coordinates: [cp.lon, cp.lat] },
          properties: {
            routeId: r.id,
            cpIndex: cp.index,
            isActive: r.id === activeRoute.id,
            color: RISK_COLORS[cp.risk.slug],
          },
        }))
      );
      cpSource.setData({ type: "FeatureCollection", features: cpFeatures });

      originMarkerRef.current?.remove();
      originMarkerRef.current = new maplibregl.Marker({
        element: createPinElement("A", "#0f172a"),
      })
        .setLngLat([analysis.origin.lon, analysis.origin.lat])
        .addTo(map);

      destMarkerRef.current?.remove();
      destMarkerRef.current = new maplibregl.Marker({
        element: createPinElement("B", "#0284c7"),
      })
        .setLngLat([analysis.destination.lon, analysis.destination.lat])
        .addTo(map);
    };

    if (loadedRef.current) syncGeometry();
    else map.once("load", syncGeometry);
  }, [analysis, selectedRouteId]);

  // Fit bounds once per new analysis payload
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !analysis) return;

    const fitAll = () => {
      const bounds = new maplibregl.LngLatBounds();
      for (const r of analysis.routes) {
        for (const coord of r.coordinates) {
          bounds.extend(coord);
        }
      }
      if (!bounds.isEmpty()) {
        map.resize();
        map.fitBounds(bounds, {
          padding: { top: 64, bottom: 130, left: 56, right: 56 },
          maxZoom: 12,
          duration: 700,
        });
      }
    };

    if (loadedRef.current) fitAll();
    else map.once("load", fitAll);
  }, [analysis]);

  // Fly to checkpoint clicked in sidebar
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !analysis || !focusedCheckpoint || !loadedRef.current) return;
    const route = analysis.routes.find((r) => r.id === focusedCheckpoint.routeId);
    if (!route) return;
    const cp = focusedCheckpoint.checkpoint;
    map.flyTo({ center: [cp.lon, cp.lat], zoom: Math.max(map.getZoom(), 7), duration: 500 });
    popupRef.current?.remove();
    popupRef.current = new maplibregl.Popup({ offset: 12, maxWidth: "300px" })
      .setLngLat([cp.lon, cp.lat])
      .setHTML(renderPopupHtml(route.name, cp))
      .addTo(map);
  }, [analysis, focusedCheckpoint]);

  // High-frequency 60fps heatmap + truck position update when scrubbing 0-48h slider
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loadedRef.current) return;

    if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    rafRef.current = requestAnimationFrame(() => {
      const hmSource = map.getSource("corridor-heatmap") as maplibregl.GeoJSONSource | undefined;
      if (hmSource) {
        if (!analysis || !heatmapVisible) {
          hmSource.setData(EMPTY_FC);
        } else {
          hmSource.setData(buildHeatmapGeoJson(analysis.corridor_heatmap, hourIndex, heatmapMetric));
        }
      }

      if (map.getLayer("corridor-heatmap-layer")) {
        map.setLayoutProperty(
          "corridor-heatmap-layer",
          "visibility",
          heatmapVisible && analysis ? "visible" : "none"
        );
      }

      if (analysis) {
        const activeRoute =
          analysis.routes.find((r) => r.id === selectedRouteId) ?? analysis.routes[0];
        const ride = getTruckRideState(activeRoute, hourIndex);
        if (ride.position) {
          if (!truckMarkerRef.current) {
            const el = createTruckElement();
            updateTruckElementState(el, ride.arrived);
            truckMarkerRef.current = new maplibregl.Marker({ element: el })
              .setLngLat(ride.position)
              .addTo(map);
          } else {
            updateTruckElementState(truckMarkerRef.current.getElement(), ride.arrived);
            truckMarkerRef.current.setLngLat(ride.position);
          }
        }
      } else {
        truckMarkerRef.current?.remove();
        truckMarkerRef.current = null;
      }
    });

    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    };
  }, [analysis, selectedRouteId, hourIndex, heatmapMetric, heatmapVisible]);

  return <div ref={containerRef} className="w-full h-full" />;
}
