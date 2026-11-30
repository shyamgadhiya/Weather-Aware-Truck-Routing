from urllib.parse import urlparse

import httpx
from django.conf import settings


class UpstreamServiceError(Exception):
    """Raised when an external geocoding, routing, or weather API fails."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _extract_error_reason(response: httpx.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict):
            for key in ("error", "reason", "message", "detail"):
                val = data.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()[:160]
                if isinstance(val, dict) and val.get("description"):
                    return str(val["description"]).strip()[:160]
    except ValueError:
        pass
    text = response.text.strip()
    return text[:120] if text else ""


def _handle_request(method: str, url: str, **kwargs) -> dict | list:
    req_headers = {"User-Agent": "WeatherAwareTruckRouting/1.0"}
    if extra := kwargs.pop("headers", None):
        req_headers.update(extra)
    host = urlparse(url).netloc or url
    try:
        with httpx.Client(timeout=settings.UPSTREAM_TIMEOUT_SEC) as client:
            resp = client.request(method, url, headers=req_headers, **kwargs)
            resp.raise_for_status()
            return resp.json()
    except httpx.TimeoutException as exc:
        raise UpstreamServiceError(f"{host} timed out") from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        reason = _extract_error_reason(exc.response)
        msg = f"{host} returned HTTP {code}" + (f": {reason}" if reason else "")
        raise UpstreamServiceError(msg, status_code=code) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise UpstreamServiceError(f"{host} connection error: {exc}") from exc


def get_json(url: str, params: dict | None = None, headers: dict | None = None) -> dict | list:
    """Execute a bounded GET request and return decoded JSON or raise UpstreamServiceError."""
    return _handle_request("GET", url, params=params, headers=headers)


def post_json(url: str, json_body: dict, headers: dict | None = None) -> dict | list:
    """Execute a bounded POST JSON request and return decoded JSON or raise UpstreamServiceError."""
    return _handle_request("POST", url, json=json_body, headers=headers)
