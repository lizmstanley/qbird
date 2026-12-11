from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from qbird.core.areas import find_area_for_point, point_in_area
from qbird.core.birding_schema.count_area_schema import CountArea, MultiPolygon, Polygon
from qbird.core.birding_schema.lat_lng_schema import LatLng

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "birding_schema" / "area-lookup.json"


def _load_fixture() -> tuple[list[CountArea], list[dict[str, Any]]]:
    raw = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    areas: list[CountArea] = []
    for item in raw["areas"]:
        b = item["boundary"]
        boundary: Polygon | MultiPolygon
        if b["type"] == "Polygon":
            boundary = Polygon(type="Polygon", coordinates=b["coordinates"])
        else:
            boundary = MultiPolygon(type="MultiPolygon", coordinates=b["coordinates"])
        areas.append(
            CountArea(
                code=item["code"],
                label=item.get("label"),
                boundary=boundary,
            )
        )
    return areas, raw["cases"]


_AREAS, _CASES = _load_fixture()


@pytest.mark.parametrize("case", _CASES, ids=lambda c: str(c["id"]))
def test_birding_schema_area_lookup_cases(case: dict[str, Any]) -> None:
    point = LatLng(lat=float(case["point"]["lat"]), lng=float(case["point"]["lng"]))
    assert find_area_for_point(point, _AREAS) == case["expectedCode"]


def test_point_on_polygon_vertex_counts_as_inside() -> None:
    assert find_area_for_point(LatLng(lat=0.0, lng=0.0), _AREAS) == "A"


def test_point_on_hole_boundary_counts_as_inside() -> None:
    assert find_area_for_point(LatLng(lat=0.4, lng=2.4), _AREAS) == "C"


def test_empty_areas_returns_none() -> None:
    assert find_area_for_point(LatLng(lat=0.5, lng=0.5), []) is None


def test_non_finite_point_raises() -> None:
    with pytest.raises(ValueError, match="finite"):
        point_in_area(LatLng(lat=math.nan, lng=0.0), _AREAS[0])
