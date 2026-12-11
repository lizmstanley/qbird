from __future__ import annotations

import json
import math
from pathlib import Path
from typing import TypedDict, cast

import pytest
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsDistanceArea,
    QgsPointXY,
    QgsProject,
)
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import Qt

from qbird.circle_dialog import CountCircleDialog, canvas_point_to_wgs84
from qbird.circle_layer import add_count_circle_layer, create_count_circle_layer
from qbird.core.birding_schema.count_circle_schema import CountCircle
from qbird.core.birding_schema.lat_lng_schema import LatLng
from qbird.core.circle import (
    CBC_DIAMETER_MILES,
    CBC_RADIUS_MILES,
    build_count_circle_ring,
    haversine_miles,
    validate_center,
)

CIRCLE_CASES_PATH = Path(__file__).parent / "fixtures" / "birding_schema" / "circle.json"


class _CenterDict(TypedDict):
    lat: float
    lng: float


class _CircleCaseDict(TypedDict):
    id: str
    center: _CenterDict


class _CircleCasesFile(TypedDict):
    radiusMiles: float
    toleranceMiles: float
    earthRadiusKm: float
    minVertices: int
    cases: list[_CircleCaseDict]


def _load_circle_cases() -> _CircleCasesFile:
    return cast(_CircleCasesFile, json.loads(CIRCLE_CASES_PATH.read_text(encoding="utf-8")))


@pytest.mark.parametrize(
    "case",
    _load_circle_cases()["cases"],
    ids=lambda c: c["id"],
)
def test_birding_schema_circle_cases(case: _CircleCaseDict) -> None:
    spec = _load_circle_cases()
    radius_miles = float(spec["radiusMiles"])
    tolerance_miles = float(spec["toleranceMiles"])
    earth_radius_km = float(spec["earthRadiusKm"])
    min_vertices = int(spec["minVertices"])

    center_data = case["center"]
    center = LatLng(lat=float(center_data["lat"]), lng=float(center_data["lng"]))
    ring = build_count_circle_ring(CountCircle(center=center))

    assert ring[0] == ring[-1], "Ring must be closed"
    distinct_vertices = set(ring[:-1])
    assert len(distinct_vertices) >= min_vertices

    for vertex in ring[:-1]:
        distance = haversine_miles(center, vertex, earth_radius_km=earth_radius_km)
        assert abs(distance - radius_miles) <= tolerance_miles


@pytest.mark.parametrize(
    ("lat", "lng"),
    [
        (91.0, 0.0),
        (-90.1, 0.0),
        (0.0, 180.1),
        (0.0, -181.0),
        (math.nan, 0.0),
        (0.0, math.inf),
    ],
)
def test_validate_center_rejects_invalid_coordinates(lat: float, lng: float) -> None:
    with pytest.raises(ValueError):
        validate_center(LatLng(lat=lat, lng=lng))


def test_build_count_circle_ring_rejects_too_few_vertices() -> None:
    circle = CountCircle(center=LatLng(lat=44.5, lng=-93.0))
    with pytest.raises(ValueError, match="at least 64"):
        build_count_circle_ring(circle, num_vertices=32)


def test_create_count_circle_layer_geometry_and_attributes() -> None:
    circle = CountCircle(center=LatLng(lat=44.5, lng=-93.0))
    layer = create_count_circle_layer(circle)

    assert layer.isValid()
    assert layer.crs().authid() == "EPSG:4326"
    assert layer.featureCount() == 1

    feature = next(layer.getFeatures())
    assert feature["center_lat"] == pytest.approx(44.5)
    assert feature["center_lng"] == pytest.approx(-93.0)
    assert feature["diameter_miles"] == pytest.approx(CBC_DIAMETER_MILES)
    assert feature["radius_miles"] == pytest.approx(CBC_RADIUS_MILES)

    polygon = feature.geometry().asPolygon()
    assert len(polygon) == 1
    assert len(polygon[0]) == 129
    assert polygon[0][0] == polygon[0][-1]


@pytest.mark.parametrize("project_crs_id", ["EPSG:3857", "EPSG:32615", "EPSG:4326"])
def test_circle_layer_is_accurate_in_projected_crs(project_crs_id: str) -> None:
    project = QgsProject()
    project_crs = QgsCoordinateReferenceSystem(project_crs_id)
    project.setCrs(project_crs)

    center = LatLng(lat=44.5, lng=-93.0)
    layer = add_count_circle_layer(CountCircle(center=center), project=project)
    assert layer.id() in project.mapLayers()

    feature = next(layer.getFeatures())
    geom = feature.geometry()
    to_project = QgsCoordinateTransform(layer.crs(), project_crs, project)
    geom.transform(to_project)

    distance_area = QgsDistanceArea()
    distance_area.setSourceCrs(project_crs, project.transformContext())
    distance_area.setEllipsoid("WGS84")

    center_pt = to_project.transform(QgsPointXY(center.lng, center.lat))
    ring = geom.asPolygon()[0]
    for vertex in ring[:-1]:
        meters = distance_area.measureLine(center_pt, vertex)
        miles = meters / 1609.344
        assert abs(miles - CBC_RADIUS_MILES) <= 0.06


def test_canvas_point_to_wgs84_transforms_projected_point() -> None:
    project = QgsProject()
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    mercator = QgsCoordinateReferenceSystem("EPSG:3857")
    forward = QgsCoordinateTransform(wgs84, mercator, project)
    projected = forward.transform(QgsPointXY(-93.0, 44.5))

    result = canvas_point_to_wgs84(projected, mercator, project)
    assert result.lat == pytest.approx(44.5, abs=1e-6)
    assert result.lng == pytest.approx(-93.0, abs=1e-6)


def test_dialog_draws_circle_from_typed_coordinates() -> None:
    project = QgsProject()
    dialog = CountCircleDialog(project=project)
    dialog.set_center(LatLng(lat=44.5, lng=-93.0))

    dialog._on_draw()

    assert dialog.created_layer is not None
    assert dialog.created_layer.id() in project.mapLayers()


def test_dialog_rejects_invalid_coordinates() -> None:
    project = QgsProject()
    dialog = CountCircleDialog(project=project)
    dialog._lat_input.setText("95.0")
    dialog._lng_input.setText("-93.0")

    dialog._on_draw()

    assert dialog.created_layer is None
    assert "between -90 and 90" in dialog.status_text


def test_dialog_pick_on_map_populates_coordinates() -> None:
    project = QgsProject()
    canvas = QgsMapCanvas()
    mercator = QgsCoordinateReferenceSystem("EPSG:3857")
    canvas.setDestinationCrs(mercator)

    dialog = CountCircleDialog(map_canvas=canvas, project=project)
    dialog._on_pick_on_map()
    assert dialog._map_tool is not None

    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    forward = QgsCoordinateTransform(wgs84, mercator, project)
    clicked = forward.transform(QgsPointXY(-93.0, 44.5))
    dialog._map_tool.canvasClicked.emit(clicked, Qt.LeftButton)

    assert float(dialog.latitude_text) == pytest.approx(44.5, abs=1e-5)
    assert float(dialog.longitude_text) == pytest.approx(-93.0, abs=1e-5)
    assert dialog._map_tool is None


@pytest.mark.parametrize("lat", [90.0, -90.0])
def test_build_count_circle_ring_handles_exact_poles(lat: float) -> None:
    center = LatLng(lat=lat, lng=0.0)
    ring = build_count_circle_ring(CountCircle(center=center))

    assert ring[0] == ring[-1]
    assert len(set(ring[:-1])) == 128
    for vertex in ring[:-1]:
        assert abs(haversine_miles(center, vertex) - CBC_RADIUS_MILES) <= 0.06


def test_dialog_re_shows_when_map_tool_is_deactivated() -> None:
    project = QgsProject()
    canvas = QgsMapCanvas()
    dialog = CountCircleDialog(map_canvas=canvas, project=project)

    dialog._on_pick_on_map()
    assert dialog._map_tool is not None
    assert not dialog.isVisible()

    dialog._map_tool.deactivated.emit()

    assert dialog._map_tool is None
    assert dialog.isVisible()
