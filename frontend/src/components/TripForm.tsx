import { useState } from "react";
import { ArrowUpDown, Loader2, Navigation, Scale } from "lucide-react";
import { geocodePlaces } from "../api/client";
import type { AnalyzeTripRequest, GeoPlace, IntervalMiles } from "../types/routing";
import { toLocalDateTimeInputValue } from "../utils/formatters";
import { PlaceAutocomplete } from "./PlaceAutocomplete";

interface TripFormProps {
  loading: boolean;
  onSubmit: (req: AnalyzeTripRequest) => void;
}

const PRESET_CORRIDORS: {
  name: string;
  origin: GeoPlace;
  destination: GeoPlace;
}[] = [
  {
    name: "Chicago → Denver",
    origin: { label: "Chicago, Illinois, United States", lon: -87.6298, lat: 41.8781 },
    destination: { label: "Denver, Colorado, United States", lon: -104.9903, lat: 39.7392 },
  },
  {
    name: "Dallas → Atlanta",
    origin: { label: "Dallas, Texas, United States", lon: -96.797, lat: 32.7767 },
    destination: { label: "Atlanta, Georgia, United States", lon: -84.388, lat: 33.749 },
  },
  {
    name: "Seattle → Salt Lake City",
    origin: { label: "Seattle, Washington, United States", lon: -122.3321, lat: 47.6062 },
    destination: { label: "Salt Lake City, Utah, United States", lon: -111.891, lat: 40.7608 },
  },
];

export function TripForm({ loading, onSubmit }: TripFormProps) {
  const [origin, setOrigin] = useState<GeoPlace | null>(PRESET_CORRIDORS[0].origin);
  const [originText, setOriginText] = useState(PRESET_CORRIDORS[0].origin.label);
  const [destination, setDestination] = useState<GeoPlace | null>(PRESET_CORRIDORS[0].destination);
  const [destText, setDestText] = useState(PRESET_CORRIDORS[0].destination.label);

  const [departureLocal, setDepartureLocal] = useState(() => {
    const now = new Date();
    now.setMinutes(Math.ceil(now.getMinutes() / 15) * 15, 0, 0);
    return toLocalDateTimeInputValue(now);
  });
  const [loadWeight, setLoadWeight] = useState<string>("42000");
  const [intervalMiles, setIntervalMiles] = useState<IntervalMiles>(25);
  const [formError, setFormError] = useState<string | null>(null);
  const [resolving, setResolving] = useState(false);

  const weightNum = Number(loadWeight) || 0;

  const handleSwap = () => {
    setOrigin(destination);
    setOriginText(destText);
    setDestination(origin);
    setDestText(originText);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    const parsedWeight = Number(loadWeight);
    if (!Number.isFinite(parsedWeight) || parsedWeight < 0) {
      setFormError("Enter a valid load weight in pounds (0 lb or higher).");
      return;
    }

    const depDate = new Date(departureLocal);
    if (Number.isNaN(depDate.getTime())) {
      setFormError("Select a valid departure date and time.");
      return;
    }

    let resolvedOrigin = origin;
    let resolvedDest = destination;

    if (!resolvedOrigin || !resolvedDest) {
      setResolving(true);
      try {
        if (!resolvedOrigin && originText.trim().length >= 2) {
          const hits = await geocodePlaces(originText);
          if (hits.length > 0) {
            resolvedOrigin = hits[0];
            setOrigin(hits[0]);
            setOriginText(hits[0].label);
          }
        }
        if (!resolvedDest && destText.trim().length >= 2) {
          const hits = await geocodePlaces(destText);
          if (hits.length > 0) {
            resolvedDest = hits[0];
            setDestination(hits[0]);
            setDestText(hits[0].label);
          }
        }
      } catch {
        setFormError("Could not geocode origin or destination. Pick a suggestion from the dropdown.");
        setResolving(false);
        return;
      }
      setResolving(false);
    }

    if (!resolvedOrigin || !resolvedDest) {
      setFormError("Please select both origin and destination locations.");
      return;
    }

    onSubmit({
      origin: resolvedOrigin,
      destination: resolvedDest,
      departure_time: depDate.toISOString(),
      load_weight_lb: parsedWeight,
      interval_miles: intervalMiles,
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-3.5">
      <div className="flex flex-wrap gap-1.5">
        {PRESET_CORRIDORS.map((preset) => (
          <button
            key={preset.name}
            type="button"
            onClick={() => {
              setOrigin(preset.origin);
              setOriginText(preset.origin.label);
              setDestination(preset.destination);
              setDestText(preset.destination.label);
              setFormError(null);
            }}
            className="text-[11px] font-medium px-2 py-1 rounded-md bg-slate-100 hover:bg-sky-100 text-slate-700 hover:text-sky-900 transition"
          >
            {preset.name}
          </button>
        ))}
      </div>

      <div className="space-y-2.5 relative">
        <PlaceAutocomplete
          id="origin-input"
          label="Origin"
          placeholder="City, state, or address"
          value={origin}
          displayText={originText}
          onTextChange={setOriginText}
          onSelect={setOrigin}
        />

        <div className="flex justify-end -my-1.5 relative z-10 pr-2">
          <button
            type="button"
            onClick={handleSwap}
            title="Swap origin and destination"
            className="p-1.5 rounded-full bg-white border border-slate-200 shadow-xs hover:bg-slate-50 text-slate-600"
          >
            <ArrowUpDown className="w-3.5 h-3.5" />
          </button>
        </div>

        <PlaceAutocomplete
          id="destination-input"
          label="Destination"
          placeholder="City, state, or address"
          value={destination}
          displayText={destText}
          onTextChange={setDestText}
          onSelect={setDestination}
        />
      </div>

      <div className="grid grid-cols-2 gap-2.5">
        <div>
          <label
            htmlFor="departure-input"
            className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1"
          >
            Departure
          </label>
          <input
            id="departure-input"
            type="datetime-local"
            value={departureLocal}
            onChange={(e) => setDepartureLocal(e.target.value)}
            className="w-full px-2.5 py-2 text-xs rounded-lg border border-slate-300 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/30 focus:border-sky-500"
          />
        </div>

        <div>
          <label
            htmlFor="weight-input"
            className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1"
          >
            Load Weight (lb)
          </label>
          <div className="relative">
            <Scale className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              id="weight-input"
              type="number"
              min={0}
              max={200000}
              step={500}
              value={loadWeight}
              onChange={(e) => setLoadWeight(e.target.value)}
              className="w-full pl-8 pr-2.5 py-2 text-xs rounded-lg border border-slate-300 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/30 focus:border-sky-500"
            />
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between gap-2 text-[11px]">
        <div className="flex gap-1">
          {[25000, 35000, 45000].map((w) => (
            <button
              key={w}
              type="button"
              onClick={() => setLoadWeight(String(w))}
              className={`px-2 py-0.5 rounded border transition ${
                weightNum === w
                  ? "bg-slate-800 text-white border-slate-800"
                  : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
              }`}
            >
              {(w / 1000).toFixed(0)}k lb
            </button>
          ))}
        </div>
        <span className="text-slate-500 font-medium">
          {weightNum > 40000
            ? "Strict rules (>30k & >40k)"
            : weightNum > 30000
              ? "Heavy rule (>30k lb)"
              : "Standard wind limits"}
        </span>
      </div>

      <div>
        <span className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1">
          Weather Checkpoint Interval
        </span>
        <div className="grid grid-cols-3 gap-1.5 bg-slate-100 p-1 rounded-lg">
          {([10, 25, 50] as IntervalMiles[]).map((val) => (
            <button
              key={val}
              type="button"
              onClick={() => setIntervalMiles(val)}
              className={`py-1.5 text-xs font-semibold rounded-md transition ${
                intervalMiles === val
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Every {val} mi
            </button>
          ))}
        </div>
      </div>

      {formError && (
        <p className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
          {formError}
        </p>
      )}

      <button
        type="submit"
        disabled={loading || resolving}
        className="w-full py-2.5 px-4 rounded-lg bg-sky-600 hover:bg-sky-700 disabled:bg-sky-400 text-white font-semibold text-sm flex items-center justify-center gap-2 shadow-xs transition cursor-pointer"
      >
        {loading || resolving ? (
          <>
            <Loader2 className="w-4 h-4 animate-spin" />
            <span>{resolving ? "Resolving locations..." : "Analyzing 3 routes & weather..."}</span>
          </>
        ) : (
          <>
            <Navigation className="w-4 h-4" />
            <span>Analyze Safest Route</span>
          </>
        )}
      </button>
    </form>
  );
}
