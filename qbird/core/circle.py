from __future__ import annotations

import math

from qbird.core.birding_schema.count_circle_schema import CountCircle
from qbird.core.birding_schema.lat_lng_schema import LatLng

CBC_DIAMETER_MILES = 15.0
CBC_RADIUS_MILES = CBC_DIAMETER_MILES / 2.0
MILES_TO_KM = 1.609344
EARTH_RADIUS_KM = 6371.0088
MIN_VERTICES = 64
DEFAULT_NUM_VERTICES = 128


def validate_center(center: LatLng) -> None:
    if not (math.isfinite(center.lat) and math.isfinite(center.lng)):
        raise ValueError("Latitude and longitude must be finite numbers.")
    if not (-90.0 <= center.lat <= 90.0):
        raise ValueError(f"Latitude must be between -90 and 90, got {center.lat}.")
    if not (-180.0 <= center.lng <= 180.0):
        raise ValueError(f"Longitude must be between -180 and 180, got {center.lng}.")


def _normalize_longitude(lng_deg: float) -> float:
    return ((lng_deg + 180.0) % 360.0) - 180.0


def haversine_miles(
    origin: LatLng,
    target: LatLng,
    *,
    earth_radius_km: float = EARTH_RADIUS_KM,
) -> float:
    lat1 = math.radians(origin.lat)
    lat2 = math.radians(target.lat)
    dlat = lat2 - lat1
    dlng = math.radians(target.lng - origin.lng)
    a = math.sin(dlat / 2.0) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return (earth_radius_km * c) / MILES_TO_KM


def build_count_circle_ring(
    circle: CountCircle,
    *,
    num_vertices: int = DEFAULT_NUM_VERTICES,
) -> list[LatLng]:
    validate_center(circle.center)
    if num_vertices < MIN_VERTICES:
        raise ValueError(f"num_vertices must be at least {MIN_VERTICES}, got {num_vertices}.")

    angular_distance = (CBC_RADIUS_MILES * MILES_TO_KM) / EARTH_RADIUS_KM

    if abs(circle.center.lat) == 90.0:
        ring_lat = math.copysign(90.0 - math.degrees(angular_distance), circle.center.lat)
        pole_ring = [
            LatLng(lat=ring_lat, lng=_normalize_longitude(-180.0 + (360.0 * i) / num_vertices))
            for i in range(num_vertices)
        ]
        pole_ring.append(pole_ring[0])
        return pole_ring

    lat1 = math.radians(circle.center.lat)
    lng1 = math.radians(circle.center.lng)
    sin_lat1 = math.sin(lat1)
    cos_lat1 = math.cos(lat1)
    sin_d = math.sin(angular_distance)
    cos_d = math.cos(angular_distance)

    ring: list[LatLng] = []
    for i in range(num_vertices):
        bearing = (2.0 * math.pi * i) / num_vertices
        sin_lat2 = sin_lat1 * cos_d + cos_lat1 * sin_d * math.cos(bearing)
        sin_lat2 = max(-1.0, min(1.0, sin_lat2))
        lat2 = math.asin(sin_lat2)
        lng2 = lng1 + math.atan2(
            math.sin(bearing) * sin_d * cos_lat1,
            cos_d - sin_lat1 * sin_lat2,
        )
        ring.append(
            LatLng(
                lat=math.degrees(lat2),
                lng=_normalize_longitude(math.degrees(lng2)),
            )
        )

    ring.append(ring[0])
    return ring
