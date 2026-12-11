from __future__ import annotations

import math
from collections.abc import Sequence

from qbird.core.birding_schema.count_area_schema import CountArea, LinearRing, Polygon
from qbird.core.birding_schema.lat_lng_schema import LatLng

_EDGE_EPSILON = 1e-12


def _point_on_segment(
    px: float,
    py: float,
    ax: float,
    ay: float,
    bx: float,
    by: float,
) -> bool:
    if (
        px < min(ax, bx) - _EDGE_EPSILON
        or px > max(ax, bx) + _EDGE_EPSILON
        or py < min(ay, by) - _EDGE_EPSILON
        or py > max(ay, by) + _EDGE_EPSILON
    ):
        return False
    dx = bx - ax
    dy = by - ay
    seg_len = math.hypot(dx, dy)
    if seg_len <= _EDGE_EPSILON:
        return math.hypot(px - ax, py - ay) <= _EDGE_EPSILON
    cross = abs(dx * (py - ay) - dy * (px - ax))
    return cross <= _EDGE_EPSILON * seg_len


def _point_in_ring(px: float, py: float, ring: LinearRing) -> tuple[bool, bool]:
    """Return (is_inside, is_on_boundary) for planar (lng, lat) coordinates."""
    n = len(ring)
    if n < 3:
        return (False, False)

    inside = False
    for i in range(n):
        p1 = ring[i]
        p2 = ring[(i + 1) % n]
        x1, y1 = float(p1[0]), float(p1[1])
        x2, y2 = float(p2[0]), float(p2[1])
        if _point_on_segment(px, py, x1, y1, x2, y2):
            return (True, True)
        if (y1 > py) != (y2 > py):
            x_intersect = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < x_intersect:
                inside = not inside
    return (inside, False)


def _point_in_polygon_rings(px: float, py: float, rings: Sequence[LinearRing]) -> bool:
    if not rings:
        return False
    inside, on_edge = _point_in_ring(px, py, rings[0])
    if not inside and not on_edge:
        return False
    for hole in rings[1:]:
        in_hole, on_hole_edge = _point_in_ring(px, py, hole)
        if in_hole and not on_hole_edge:
            return False
    return True


def point_in_area(point: LatLng, area: CountArea) -> bool:
    """Return True if point falls inside or on the boundary of area (outside any holes)."""
    if not (math.isfinite(point.lat) and math.isfinite(point.lng)):
        raise ValueError("Latitude and longitude must be finite numbers.")
    px, py = point.lng, point.lat
    if isinstance(area.boundary, Polygon):
        return _point_in_polygon_rings(px, py, area.boundary.coordinates)
    return any(_point_in_polygon_rings(px, py, poly) for poly in area.boundary.coordinates)


def find_area_for_point(point: LatLng, areas: Sequence[CountArea]) -> str | None:
    """Return the code of the first area in list order containing point, or None."""
    for area in areas:
        if point_in_area(point, area):
            return area.code
    return None
