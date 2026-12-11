from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any, TypeVar

from qbird.core.birding_schema.ebird_hotspot_schema import EbirdHotspot
from qbird.core.birding_schema.ebird_observation_schema import EbirdObservation

EBIRD_API_BASE = "https://api.ebird.org/v2"
EBIRD_SITE_URL = "https://ebird.org"
EBIRD_KEY_REQUEST_URL = "https://ebird.org/api/keygen"
EBIRD_API_TOKEN_HEADER = "x-ebirdapitoken"  # noqa: S105 - HTTP header name, not a secret

DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_BACKOFF_SECONDS = 0.5

_RETRYABLE_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})
_AUTH_REJECTED_STATUSES = frozenset({401, 403})
_MIN_PRINTABLE_ASCII = 0x21
_MAX_PRINTABLE_ASCII = 0x7E

T = TypeVar("T")


class EbirdError(Exception):
    """Base error for all eBird client failures."""


class EbirdKeyRejectedError(EbirdError):
    """Raised when the eBird API key is empty, malformed, or rejected by eBird."""


class EbirdUnreachableError(EbirdError):
    """Raised when eBird cannot be reached due to network, timeout, or transient server errors."""


class EbirdUnexpectedResponseError(EbirdError):
    """Raised when eBird returns an unexpected HTTP status, invalid JSON, or invalid payload."""


def _is_finite_number(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _is_latitude(value: object) -> bool:
    return _is_finite_number(value) and -90.0 <= float(value) <= 90.0  # type: ignore[arg-type]


def _is_longitude(value: object) -> bool:
    return _is_finite_number(value) and -180.0 <= float(value) <= 180.0  # type: ignore[arg-type]


def _is_non_negative_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _require_str(record: dict[str, object], key: str, *, non_empty: bool = False) -> str:
    value = record.get(key)
    if not isinstance(value, str) or (non_empty and value == ""):
        raise EbirdUnexpectedResponseError(f"eBird payload field '{key}' is missing or invalid.")
    return value


def _require_lat(record: dict[str, object]) -> float:
    value = record.get("lat")
    if not _is_latitude(value):
        raise EbirdUnexpectedResponseError("eBird payload field 'lat' is missing or out of range.")
    return float(value)  # type: ignore[arg-type]


def _require_lng(record: dict[str, object]) -> float:
    value = record.get("lng")
    if not _is_longitude(value):
        raise EbirdUnexpectedResponseError("eBird payload field 'lng' is missing or out of range.")
    return float(value)  # type: ignore[arg-type]


def parse_ebird_hotspot(payload: object) -> EbirdHotspot:
    """Validate and convert a raw eBird hotspot JSON object into an EbirdHotspot."""
    if not isinstance(payload, dict):
        raise EbirdUnexpectedResponseError("eBird hotspot payload must be a JSON object.")

    loc_id = _require_str(payload, "locId", non_empty=True)
    loc_name = _require_str(payload, "locName")
    lat = _require_lat(payload)
    lng = _require_lng(payload)

    num_species: int | None = None
    if "numSpeciesAllTime" in payload:
        raw_count = payload["numSpeciesAllTime"]
        if not _is_non_negative_int(raw_count):
            raise EbirdUnexpectedResponseError("eBird hotspot 'numSpeciesAllTime' is invalid.")
        num_species = raw_count

    latest_obs_dt: str | None = None
    if "latestObsDt" in payload:
        raw_dt = payload["latestObsDt"]
        if not isinstance(raw_dt, str):
            raise EbirdUnexpectedResponseError("eBird hotspot 'latestObsDt' is invalid.")
        latest_obs_dt = raw_dt

    return EbirdHotspot(
        locId=loc_id,
        locName=loc_name,
        lat=lat,
        lng=lng,
        numSpeciesAllTime=num_species,
        latestObsDt=latest_obs_dt,
    )


def parse_ebird_observation(payload: object) -> EbirdObservation:
    """Validate and convert a raw eBird observation JSON object into an EbirdObservation."""
    if not isinstance(payload, dict):
        raise EbirdUnexpectedResponseError("eBird observation payload must be a JSON object.")

    species_code = _require_str(payload, "speciesCode", non_empty=True)
    com_name = _require_str(payload, "comName")
    sci_name = _require_str(payload, "sciName")
    loc_id = _require_str(payload, "locId", non_empty=True)
    loc_name = _require_str(payload, "locName")
    obs_dt = _require_str(payload, "obsDt")
    lat = _require_lat(payload)
    lng = _require_lng(payload)
    sub_id = _require_str(payload, "subId", non_empty=True)

    how_many: int | None = None
    if "howMany" in payload:
        raw_count = payload["howMany"]
        if not _is_non_negative_int(raw_count):
            raise EbirdUnexpectedResponseError("eBird observation 'howMany' is invalid.")
        how_many = raw_count

    obs_valid: bool | None = None
    if "obsValid" in payload:
        raw_valid = payload["obsValid"]
        if not isinstance(raw_valid, bool):
            raise EbirdUnexpectedResponseError("eBird observation 'obsValid' is invalid.")
        obs_valid = raw_valid

    return EbirdObservation(
        speciesCode=species_code,
        comName=com_name,
        sciName=sci_name,
        locId=loc_id,
        locName=loc_name,
        obsDt=obs_dt,
        lat=lat,
        lng=lng,
        subId=sub_id,
        howMany=how_many,
        obsValid=obs_valid,
    )


def _validate_api_key(api_key: str) -> str:
    cleaned = api_key.strip()
    if not cleaned or any(
        not (_MIN_PRINTABLE_ASCII <= ord(ch) <= _MAX_PRINTABLE_ASCII) for ch in cleaned
    ):
        raise EbirdKeyRejectedError(
            "The eBird API key is empty or contains invalid characters. "
            "Copy the key again from eBird."
        )
    return cleaned


def _clamp_back_days(back_days: int) -> int:
    return max(1, min(30, back_days))


def _clamp_dist_km(dist_km: float) -> int:
    return max(1, min(50, round(dist_km)))


class EbirdClient:
    """Standard-library eBird API 2.0 client."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_seconds: float = DEFAULT_BACKOFF_SECONDS,
        opener: Callable[..., Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = _validate_api_key(api_key)
        self._timeout = timeout
        self._max_retries = max(0, max_retries)
        self._backoff_seconds = max(0.0, backoff_seconds)
        self._opener = opener if opener is not None else urllib.request.urlopen
        self._sleep = sleep

    def __repr__(self) -> str:
        return f"EbirdClient(timeout={self._timeout!r}, max_retries={self._max_retries!r})"

    def validate_key(self) -> None:
        """Verify that the configured eBird API key is accepted by eBird."""
        data = self._request_json("/ref/region/info/US")
        if not isinstance(data, dict):
            raise EbirdUnexpectedResponseError("eBird returned an unexpected response.")

    def fetch_nearby_hotspots(
        self, lat: float, lng: float, *, dist_km: float = 25.0
    ) -> list[EbirdHotspot]:
        """Fetch eBird hotspots near a coordinate."""
        data = self._request_json(
            "/ref/hotspot/geo",
            {
                "lat": lat,
                "lng": lng,
                "dist": _clamp_dist_km(dist_km),
                "fmt": "json",
            },
        )
        return self._parse_list(data, parse_ebird_hotspot)

    def fetch_recent_observations(
        self,
        lat: float,
        lng: float,
        *,
        dist_km: float = 25.0,
        back_days: int = 7,
    ) -> list[EbirdObservation]:
        """Fetch recent eBird observations near a coordinate."""
        data = self._request_json(
            "/data/obs/geo/recent",
            {
                "lat": lat,
                "lng": lng,
                "dist": _clamp_dist_km(dist_km),
                "back": _clamp_back_days(back_days),
                "fmt": "json",
            },
        )
        return self._parse_list(data, parse_ebird_observation)

    def fetch_recent_notable_observations(
        self,
        lat: float,
        lng: float,
        *,
        dist_km: float = 25.0,
        back_days: int = 7,
    ) -> list[EbirdObservation]:
        """Fetch recent notable eBird observations near a coordinate."""
        data = self._request_json(
            "/data/obs/geo/recent/notable",
            {
                "lat": lat,
                "lng": lng,
                "dist": _clamp_dist_km(dist_km),
                "back": _clamp_back_days(back_days),
                "detail": "simple",
                "includeProvisional": "true",
                "fmt": "json",
            },
        )
        return self._parse_list(data, parse_ebird_observation)

    def _parse_list(self, data: object, parser: Callable[[object], T]) -> list[T]:
        if not isinstance(data, list):
            raise EbirdUnexpectedResponseError("eBird returned a non-list response.")
        return [parser(item) for item in data]

    def _request_json(
        self,
        path: str,
        params: dict[str, str | int | float] | None = None,
    ) -> object:
        url = f"{EBIRD_API_BASE}{path}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"

        request = urllib.request.Request(  # noqa: S310 - URL is always under HTTPS EBIRD_API_BASE
            url,
            headers={
                EBIRD_API_TOKEN_HEADER: self._api_key,
                "Accept": "application/json",
                "User-Agent": "QBird",
            },
            method="GET",
        )

        attempts = self._max_retries + 1
        for attempt in range(attempts):
            try:
                with self._opener(request, timeout=self._timeout) as response:
                    raw_body: bytes = response.read()
                break
            except urllib.error.HTTPError as exc:
                if exc.code in _AUTH_REJECTED_STATUSES:
                    raise EbirdKeyRejectedError(
                        "eBird rejected the API key. Check your key in QBird Settings."
                    ) from None
                if exc.code in _RETRYABLE_HTTP_STATUSES:
                    if attempt + 1 < attempts:
                        self._sleep(self._backoff_seconds * (2**attempt))
                        continue
                    raise EbirdUnreachableError(
                        f"eBird is temporarily unavailable (HTTP {exc.code}). Try again later."
                    ) from None
                raise EbirdUnexpectedResponseError(
                    f"eBird returned an unexpected HTTP status ({exc.code})."
                ) from None
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt + 1 < attempts:
                    self._sleep(self._backoff_seconds * (2**attempt))
                    continue
                raise EbirdUnreachableError(
                    "Could not reach eBird. Check your internet connection and try again."
                ) from None

        try:
            return json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise EbirdUnexpectedResponseError("eBird returned an invalid JSON response.") from exc
