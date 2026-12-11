from __future__ import annotations

import math
import urllib.parse
from collections.abc import Iterable
from dataclasses import dataclass

from qbird.core.birding_schema.ebird_hotspot_schema import EbirdHotspot
from qbird.core.ebird import EBIRD_SITE_URL

EARTH_RADIUS_KM = 6371.0088
KM_PER_DEGREE_LAT = 111.32
MAX_EBIRD_DIST_KM = 50.0
MAX_QUERY_TILES = 25


class AreaTooLargeError(ValueError):
    """Raised when the requested area is too large to cover within the tile limit."""


@dataclass(frozen=True)
class BoundingBox:
    """WGS84 geographic bounding box in decimal degrees."""

    min_lat: float
    max_lat: float
    min_lng: float
    max_lng: float

    def __post_init__(self) -> None:
        if not (-90.0 <= self.min_lat <= self.max_lat <= 90.0):
            raise ValueError("BoundingBox latitudes must satisfy -90 <= min_lat <= max_lat <= 90.")
        if not (-180.0 <= self.min_lng <= self.max_lng <= 180.0):
            raise ValueError(
                "BoundingBox longitudes must satisfy -180 <= min_lng <= max_lng <= 180."
            )

    @property
    def center_lat(self) -> float:
        return (self.min_lat + self.max_lat) / 2.0

    @property
    def center_lng(self) -> float:
        return (self.min_lng + self.max_lng) / 2.0

    def contains(self, lat: float, lng: float) -> bool:
        return self.min_lat <= lat <= self.max_lat and self.min_lng <= lng <= self.max_lng


@dataclass(frozen=True)
class GeoQueryCircle:
    """A single eBird geo query center and radius in kilometers."""

    lat: float
    lng: float
    dist_km: float


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Return the great-circle distance in kilometers between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def _clamp_lat(lat: float) -> float:
    return max(-90.0, min(90.0, lat))


def _normalize_lng(lng: float) -> float:
    if -180.0 <= lng <= 180.0:
        return lng
    return ((lng + 180.0) % 360.0) - 180.0


def bbox_center_and_radius_km(
    min_lat: float,
    min_lng: float,
    max_lat: float,
    max_lng: float,
) -> tuple[float, float, float]:
    """Return (center_lat, center_lng, radius_km) covering a WGS84 bounding box."""
    if not all(math.isfinite(val) for val in (min_lat, min_lng, max_lat, max_lng)):
        raise ValueError("Bounding box coordinates must be finite.")

    clamped_min_lat = _clamp_lat(min_lat)
    clamped_max_lat = _clamp_lat(max_lat)
    center_lat = _clamp_lat((clamped_min_lat + clamped_max_lat) / 2.0)
    center_lng = _normalize_lng((min_lng + max_lng) / 2.0)

    half_lng_span = min(180.0, abs(max_lng - min_lng) / 2.0)
    corner_lng_hi = _normalize_lng(center_lng + half_lng_span)
    corner_lng_lo = _normalize_lng(center_lng - half_lng_span)
    radius_km = max(
        haversine_km(center_lat, center_lng, clamped_max_lat, corner_lng_hi),
        haversine_km(center_lat, center_lng, clamped_min_lat, corner_lng_lo),
    )
    return center_lat, center_lng, radius_km


def plan_geo_queries(
    bbox: BoundingBox,
    *,
    max_radius_km: float = MAX_EBIRD_DIST_KM,
    max_tiles: int = MAX_QUERY_TILES,
) -> list[GeoQueryCircle]:
    """Plan one or more overlapping geo query circles that cover a WGS84 bounding box."""
    center_lat = bbox.center_lat
    center_lng = bbox.center_lng
    corner_radius = max(
        haversine_km(center_lat, center_lng, bbox.min_lat, bbox.min_lng),
        haversine_km(center_lat, center_lng, bbox.max_lat, bbox.max_lng),
    )
    if corner_radius <= max_radius_km:
        dist_km = float(max(1, min(int(max_radius_km), math.ceil(corner_radius))))
        return [GeoQueryCircle(lat=center_lat, lng=center_lng, dist_km=dist_km)]

    # A circle of radius R covers an inscribed square of side R * sqrt(2).
    # Use a 0.9 overlap factor to account for latitude convergence.
    step_km = max_radius_km * math.sqrt(2.0) * 0.9
    lat_span_deg = bbox.max_lat - bbox.min_lat
    lng_span_deg = bbox.max_lng - bbox.min_lng

    lat_step_deg = step_km / KM_PER_DEGREE_LAT
    # Use the equatorward edge's cosine so longitudinal steps stay within step_km across the box.
    min_abs_lat = (
        0.0 if bbox.min_lat <= 0.0 <= bbox.max_lat else min(abs(bbox.min_lat), abs(bbox.max_lat))
    )
    cos_lat = max(0.1, math.cos(math.radians(min_abs_lat)))
    lng_step_deg = step_km / (KM_PER_DEGREE_LAT * cos_lat)

    n_lat = max(1, math.ceil(lat_span_deg / lat_step_deg))
    n_lng = max(1, math.ceil(lng_span_deg / lng_step_deg))
    if n_lat * n_lng > max_tiles:
        raise AreaTooLargeError(
            "The selected area is too large to query eBird hotspots. "
            "Zoom in or choose a smaller polygon."
        )

    circles: list[GeoQueryCircle] = []
    lat_cell = lat_span_deg / n_lat
    lng_cell = lng_span_deg / n_lng
    for i in range(n_lat):
        lat = bbox.min_lat + (i + 0.5) * lat_cell
        for j in range(n_lng):
            lng = bbox.min_lng + (j + 0.5) * lng_cell
            circles.append(GeoQueryCircle(lat=lat, lng=lng, dist_km=max_radius_km))
    return circles


def hotspot_ebird_url(loc_id: str) -> str:
    """Return the eBird web page URL for a hotspot location id."""
    return f"{EBIRD_SITE_URL}/hotspot/{urllib.parse.quote(loc_id, safe='')}"


def deduplicate_hotspots(hotspots: Iterable[EbirdHotspot]) -> list[EbirdHotspot]:
    """Deduplicate hotspots by locId while preserving first-seen order."""
    seen: set[str] = set()
    unique: list[EbirdHotspot] = []
    for hotspot in hotspots:
        if hotspot.locId not in seen:
            seen.add(hotspot.locId)
            unique.append(hotspot)
    return unique
