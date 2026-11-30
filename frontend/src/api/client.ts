import type { AnalyzeTripRequest, AnalyzeTripResponse, GeoPlace } from "../types/routing";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ?? "";

async function extractError(resp: Response): Promise<string> {
  try {
    const data = await resp.json();
    if (typeof data?.detail === "string") return data.detail;
    if (typeof data === "object" && data !== null) {
      const first = Object.values(data).flat()[0];
      if (typeof first === "string") return first;
    }
  } catch {
    // ignore JSON parse failure
  }
  return `Request failed (${resp.status})`;
}

export async function geocodePlaces(query: string, signal?: AbortSignal): Promise<GeoPlace[]> {
  if (query.trim().length < 2) return [];
  const resp = await fetch(
    `${API_BASE}/api/geocode/?q=${encodeURIComponent(query.trim())}`,
    { signal }
  );
  if (!resp.ok) {
    throw new Error(await extractError(resp));
  }
  const data = (await resp.json()) as { results?: GeoPlace[] };
  return data.results ?? [];
}

export async function analyzeTrip(
  payload: AnalyzeTripRequest,
  signal?: AbortSignal
): Promise<AnalyzeTripResponse> {
  const resp = await fetch(`${API_BASE}/api/routes/analyze/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!resp.ok) {
    throw new Error(await extractError(resp));
  }
  return (await resp.json()) as AnalyzeTripResponse;
}
