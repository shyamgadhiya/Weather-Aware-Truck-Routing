import { useEffect, useRef, useState } from "react";
import { Loader2, MapPin } from "lucide-react";
import { geocodePlaces } from "../api/client";
import type { GeoPlace } from "../types/routing";

interface PlaceAutocompleteProps {
  id: string;
  label: string;
  placeholder: string;
  value: GeoPlace | null;
  displayText: string;
  onTextChange: (text: string) => void;
  onSelect: (place: GeoPlace | null) => void;
}

export function PlaceAutocomplete({
  id,
  label,
  placeholder,
  value,
  displayText,
  onTextChange,
  onSelect,
}: PlaceAutocompleteProps) {
  const [results, setResults] = useState<GeoPlace[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  useEffect(() => {
    const trimmed = displayText.trim();
    if (value && value.label === displayText) {
      setResults([]);
      return;
    }
    if (trimmed.length < 2) {
      setResults([]);
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLoading(true);
      try {
        const items = await geocodePlaces(trimmed, controller.signal);
        setResults(items);
        setOpen(items.length > 0);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setResults([]);
        }
      } finally {
        setLoading(false);
      }
    }, 280);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [displayText, value]);

  return (
    <div ref={containerRef} className="relative">
      <label htmlFor={id} className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1">
        {label}
      </label>
      <div className="relative">
        <MapPin className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          id={id}
          type="text"
          value={displayText}
          placeholder={placeholder}
          autoComplete="off"
          onFocus={() => results.length > 0 && setOpen(true)}
          onChange={(e) => {
            onSelect(null);
            onTextChange(e.target.value);
          }}
          className={`w-full pl-9 pr-8 py-2 text-sm rounded-lg border bg-white focus:outline-none focus:ring-2 transition ${
            value
              ? "border-emerald-300 focus:ring-emerald-500/30"
              : "border-slate-300 focus:ring-sky-500/30 focus:border-sky-500"
          }`}
        />
        {loading && (
          <Loader2 className="w-4 h-4 text-sky-500 animate-spin absolute right-2.5 top-1/2 -translate-y-1/2" />
        )}
      </div>

      {open && results.length > 0 && (
        <ul
          role="listbox"
          className="absolute z-30 mt-1 w-full bg-white border border-slate-200 rounded-lg shadow-lg max-h-56 overflow-auto py-1"
        >
          {results.map((place, idx) => (
            <li key={`${place.lon}-${place.lat}-${idx}`}>
              <button
                type="button"
                onClick={() => {
                  onSelect(place);
                  onTextChange(place.label);
                  setOpen(false);
                }}
                className="w-full text-left px-3 py-2 text-xs text-slate-700 hover:bg-sky-50 hover:text-sky-900 flex items-start gap-2"
              >
                <MapPin className="w-3.5 h-3.5 text-slate-400 mt-0.5 shrink-0" />
                <span>{place.label}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
