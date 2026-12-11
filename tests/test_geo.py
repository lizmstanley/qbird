import pytest

from qbird.core.birding_schema.ebird_hotspot_schema import EbirdHotspot
from qbird.core.geo import (
    AreaTooLargeError,
    BoundingBox,
    deduplicate_hotspots,
    haversine_km,
    hotspot_ebird_url,
    plan_geo_queries,
)


def test_bounding_box_validation_and_contains() -> None:
    bbox = BoundingBox(min_lat=42.0, max_lat=42.5, min_lng=-76.8, max_lng=-76.2)

    assert bbox.center_lat == pytest.approx(42.25)
    assert bbox.center_lng == pytest.approx(-76.5)
    assert bbox.contains(42.25, -76.5)
    assert not bbox.contains(43.0, -76.5)

    with pytest.raises(ValueError, match="latitudes"):
        BoundingBox(min_lat=43.0, max_lat=42.0, min_lng=-76.8, max_lng=-76.2)

    with pytest.raises(ValueError, match="longitudes"):
        BoundingBox(min_lat=42.0, max_lat=42.5, min_lng=-76.0, max_lng=-77.0)


def test_haversine_km_zero_and_one_degree_latitude() -> None:
    assert haversine_km(42.44, -76.5, 42.44, -76.5) == pytest.approx(0.0)
    assert haversine_km(0.0, 0.0, 1.0, 0.0) == pytest.approx(111.195, abs=0.2)


def test_plan_geo_queries_small_area_uses_single_circle() -> None:
    bbox = BoundingBox(min_lat=42.40, max_lat=42.50, min_lng=-76.55, max_lng=-76.45)

    circles = plan_geo_queries(bbox)

    assert len(circles) == 1
    assert circles[0].lat == pytest.approx(42.45)
    assert circles[0].lng == pytest.approx(-76.50)
    assert 1.0 <= circles[0].dist_km <= 50.0


def test_plan_geo_queries_large_area_tiles_within_50km() -> None:
    # Roughly 111 km x 111 km near Ithaca, NY: corner radius > 50 km.
    bbox = BoundingBox(min_lat=42.0, max_lat=43.0, min_lng=-77.0, max_lng=-75.5)

    circles = plan_geo_queries(bbox)

    assert len(circles) > 1
    assert all(circle.dist_km == 50.0 for circle in circles)
    # Every corner of the bbox must be within 50 km of at least one circle center.
    corners = [
        (bbox.min_lat, bbox.min_lng),
        (bbox.min_lat, bbox.max_lng),
        (bbox.max_lat, bbox.min_lng),
        (bbox.max_lat, bbox.max_lng),
    ]
    for lat, lng in corners:
        assert any(haversine_km(lat, lng, c.lat, c.lng) <= c.dist_km for c in circles)


def test_plan_geo_queries_high_latitude_covers_equatorward_edge() -> None:
    bbox = BoundingBox(min_lat=70.0, max_lat=71.5, min_lng=20.0, max_lng=24.0)

    circles = plan_geo_queries(bbox)

    assert len(circles) > 1
    for lat in (bbox.min_lat, bbox.center_lat, bbox.max_lat):
        for lng in (bbox.min_lng, bbox.center_lng, bbox.max_lng):
            assert any(haversine_km(lat, lng, c.lat, c.lng) <= c.dist_km for c in circles)


def test_plan_geo_queries_rejects_huge_area() -> None:
    bbox = BoundingBox(min_lat=25.0, max_lat=49.0, min_lng=-125.0, max_lng=-66.0)

    with pytest.raises(AreaTooLargeError):
        plan_geo_queries(bbox)


def test_hotspot_ebird_url() -> None:
    assert hotspot_ebird_url("L109516") == "https://ebird.org/hotspot/L109516"
    assert hotspot_ebird_url("L109/516") == "https://ebird.org/hotspot/L109%2F516"


def test_deduplicate_hotspots_preserves_first_seen_order() -> None:
    h1 = EbirdHotspot(locId="L1", locName="First", lat=42.4, lng=-76.5)
    h2 = EbirdHotspot(locId="L2", locName="Second", lat=42.5, lng=-76.4)
    h1_dup = EbirdHotspot(locId="L1", locName="First Dup", lat=42.4, lng=-76.5)

    result = deduplicate_hotspots([h1, h2, h1_dup])

    assert result == [h1, h2]
