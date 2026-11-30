# Weather-Aware Truck Routing

A production-ready **React + Django** web application that helps truck drivers and dispatchers choose the safest route based on **forecast weather along each checkpoint's ETA**, **gross load weight**, and **travel time**.

## Key Capabilities

- **3 Route Options**: Fetches up to 3 distinct drivable routes between origin and destination using **Mapbox Directions** (when `MAPBOX_ACCESS_TOKEN` is set) or **OSRM** (with automatic lateral-waypoint fallback & similarity deduplication when fewer than 3 alternatives are returned).
- **Checkpoint Weather by ETA (`10 / 25 / 50 mi`)**: Samples checkpoints every **10, 25, or 50 miles** using segment-level duration interpolation (`ETA = departure + elapsed_time`) and queries **Open-Meteo** in batched multi-coordinate calls with linear temporal interpolation.
- **Exact Risk & Load Weight Engine**:
  - Evaluates Wind (`mph`), Rain (`in/hr`), and Snow (`in/hr`) thresholds at every checkpoint.
  - Applies truck load wind rules (`>=55 mph -> No Travel`, `45-54 mph + >30,000 lb -> No Travel`, `35-44 mph + >40,000 lb -> Severe`).
- **Safety-First Route Recommendation**: Ranks routes by `(no_travel_miles, severe_miles, high_miles, weighted_avg_risk, duration_seconds)` and explains the deciding factor.
- **Interactive Map & 60fps 0–48h Corridor Heatmap**:
  - **MapLibre GL JS** renders all 3 routes, risk-colored segments, clickable ETA/weather/load-rule checkpoint popups, and a WebGL **0–48 hour forecast heatmap** along the trip corridor.
  - All 49 hourly frames (`+0h..+48h`) load once per search so timeline scrubbing, Play/Pause, metric toggles (`Risk / Wind / Rain / Snow`), and live predicted truck positioning run smoothly in-memory with zero network lag.

## Weather & Load Rules

| Condition | Low (1) | Moderate (2) | High (3) | Severe (4) | No Travel (5) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Wind (`mph`)** | `< 25` | `25–34` (`[25, 35)`) | `35–44` (`[35, 45)`) | `45–54` (`[45, 55)`) | `>= 55` |
| **Rain (`in/hr`)** | `< 0.10` | `0.10–0.25` | `0.25–0.50` | `0.50–1.00` | `> 1.00` |
| **Snow (`in/hr`)** | `< 0.5` | `0.5–1.0` | `1.0–2.0` | `2.0–3.0` | `> 3.0` |

**Load Rules**:
- `>= 55 mph` → **No Travel** for any load
- `45–54 mph` + `> 30,000 lb` → **No Travel**
- `35–44 mph` + `> 40,000 lb` → **Severe**

## Architecture

- **Backend (`backend/`)**: Django 5, Django REST Framework, `httpx`, Gunicorn, WhiteNoise, PostgreSQL (`DATABASE_URL`), Redis (`REDIS_URL`).
  - `GET /api/health/` — DB + cache readiness probe
  - `GET /api/geocode/?q=...` — Cached place autocomplete (Mapbox or Photon)
  - `POST /api/routes/analyze/` — 3-route generation, ETA weather evaluation, ranking, and 49-hour corridor heatmap payload
- **Frontend (`frontend/`)**: React 19, TypeScript, Vite, Tailwind CSS, MapLibre GL JS.

## Local Development

### 1. Backend (Django)
```powershell
.\venv\Scripts\python.exe -m pip install -r backend\requirements.txt
$env:DEBUG="True"
.\venv\Scripts\python.exe backend\manage.py runserver 8000
```

### 2. Frontend (React + Vite)
```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```
Open `http://localhost:5173`. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.

### 3. Run Tests & Typechecks
```powershell
.\venv\Scripts\pytest.exe -c backend\pytest.ini backend
npm --prefix frontend test
npm --prefix frontend run build
```

## Production Deployment

### Docker Compose (Single-Command Full Stack)
```bash
cp .env.example .env
docker compose up --build -d
```
App runs at `http://localhost:8080` (Nginx serving React SPA + proxying `/api/` to Gunicorn/Django + Redis + Postgres).

### Cloud Hosting (Render + Vercel / Cloudflare Pages)
1. **Backend**: Deploy via the included [`render.yaml`](render.yaml) blueprint (provisions Django Docker web service, managed Postgres, and managed Redis cache). Optionally set `MAPBOX_ACCESS_TOKEN` for commercial Mapbox Directions/Geocoding SLA.
2. **Frontend**: Deploy `frontend/` to Vercel/Cloudflare Pages (`npm run build`, output `dist/`) with `VITE_API_BASE_URL=https://<your-render-api>.onrender.com`, and add the frontend URL to `CORS_ALLOWED_ORIGINS` on the backend.
