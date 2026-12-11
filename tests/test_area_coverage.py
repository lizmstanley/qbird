from __future__ import annotations

from collections.abc import Iterator

import pytest
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QMetaType

from qbird.area_coverage import check_count_area_coverage
from qbird.circle_layer import create_count_circle_layer
from qbird.core.birding_schema.count_circle_schema import CountCircle
from qbird.core.birding_schema.lat_lng_schema import LatLng
from qbird.coverage_dialog import CountAreaCoverageDialog


def _rect_wkt(min_x: float, min_y: float, max_x: float, max_y: float) -> str:
    return (
        f"POLYGON(({min_x} {min_y}, {max_x} {min_y}, "
        f"{max_x} {max_y}, {min_x} {max_y}, {min_x} {min_y}))"
    )


def _make_polygon_layer(
    name: str,
    polygons: list[tuple[str, QgsGeometry]],
    *,
    crs: str = "EPSG:4326",
    name_field: str = "Name",
) -> QgsVectorLayer:
    layer = QgsVectorLayer(f"Polygon?crs={crs}", name, "memory")
    provider = layer.dataProvider()
    provider.addAttributes([QgsField(name_field, QMetaType.Type.QString)])
    layer.updateFields()
    features: list[QgsFeature] = []
    for label, geom in polygons:
        feat = QgsFeature(layer.fields())
        feat.setGeometry(geom)
        feat.setAttributes([label])
        features.append(feat)
    provider.addFeatures(features)
    layer.updateExtents()
    return layer


def _make_square_circle() -> QgsVectorLayer:
    """Made-up 0.2 x 0.2 degree polygon acting as a count circle."""
    return _make_polygon_layer(
        "Test Circle",
        [("Circle", QgsGeometry.fromWkt(_rect_wkt(0.0, 0.0, 0.2, 0.2)))],
    )


@pytest.fixture
def project() -> Iterator[QgsProject]:
    proj = QgsProject.instance()
    proj.removeAllMapLayers()
    yield proj
    proj.removeAllMapLayers()


def test_clean_coverage_reports_no_gaps_or_overlaps(project: QgsProject) -> None:
    circle = _make_square_circle()
    areas = _make_polygon_layer(
        "Clean Areas",
        [
            ("West", QgsGeometry.fromWkt(_rect_wkt(0.0, 0.0, 0.1, 0.2))),
            ("East", QgsGeometry.fromWkt(_rect_wkt(0.1, 0.0, 0.2, 0.2))),
        ],
    )

    report = check_count_area_coverage(areas, circle, project=project)

    assert not report.has_issues
    assert report.gaps == ()
    assert report.overlaps == ()
    assert report.total_gap_sq_miles == 0.0
    assert report.total_overlap_sq_miles == 0.0
    assert report.issues_layer is None
    assert "No gaps or overlaps" in report.summary
    assert project.mapLayers() == {}


def test_gap_only_is_reported_with_layer_and_size(project: QgsProject) -> None:
    circle = _make_square_circle()
    areas = _make_polygon_layer(
        "Half Area",
        [("West", QgsGeometry.fromWkt(_rect_wkt(0.0, 0.0, 0.1, 0.2)))],
    )

    report = check_count_area_coverage(areas, circle, project=project)

    assert report.has_issues
    assert len(report.gaps) == 1
    assert report.overlaps == ()
    assert report.total_gap_sq_miles > 0.0
    assert "1 gap" in report.summary
    assert report.issues_layer is not None
    assert report.issues_layer.id() in project.mapLayers()
    features = list(report.issues_layer.getFeatures())
    assert len(features) == 1
    assert features[0]["issue_type"] == "gap"
    assert features[0]["area_sq_mi"] > 0.0


def test_overlap_only_is_reported_with_area_names(project: QgsProject) -> None:
    circle = _make_square_circle()
    areas = _make_polygon_layer(
        "Overlapping Areas",
        [
            ("West", QgsGeometry.fromWkt(_rect_wkt(0.0, 0.0, 0.15, 0.2))),
            ("East", QgsGeometry.fromWkt(_rect_wkt(0.05, 0.0, 0.2, 0.2))),
        ],
    )

    report = check_count_area_coverage(areas, circle, project=project)

    assert report.has_issues
    assert report.gaps == ()
    assert len(report.overlaps) == 1
    assert report.overlaps[0].areas == "West, East"
    assert report.total_overlap_sq_miles > 0.0
    assert "1 overlap" in report.summary
    assert report.issues_layer is not None
    features = list(report.issues_layer.getFeatures())
    assert len(features) == 1
    assert features[0]["issue_type"] == "overlap"
    assert features[0]["areas"] == "West, East"


def test_areas_clipped_to_circle_ignore_outside_overlap(project: QgsProject) -> None:
    circle = _make_square_circle()
    # Areas overlap outside the circle (x in [0.3, 0.4]), but split the circle cleanly at x=0.1.
    areas = _make_polygon_layer(
        "Extended Areas",
        [
            ("West", QgsGeometry.fromWkt(_rect_wkt(-0.1, -0.1, 0.1, 0.3))),
            ("East", QgsGeometry.fromWkt(_rect_wkt(0.1, -0.1, 0.4, 0.3))),
            ("Far", QgsGeometry.fromWkt(_rect_wkt(0.3, -0.1, 0.5, 0.3))),
        ],
    )

    report = check_count_area_coverage(areas, circle, project=project)

    assert not report.has_issues
    assert report.gaps == ()
    assert report.overlaps == ()


def test_works_with_cbc_count_circle_layer_and_3d_kml_style_polygons(
    project: QgsProject,
) -> None:
    circle = create_count_circle_layer(CountCircle(center=LatLng(lat=44.5, lng=-93.0)))
    # 3D PolygonZ covering the western half of the circle (as KML exports often have Z=0).
    wkt_3d = "POLYGON Z((-93.5 44.0 0, -93.0 44.0 0, -93.0 45.0 0, -93.5 45.0 0, -93.5 44.0 0))"
    areas = _make_polygon_layer("KML Areas", [("West Half", QgsGeometry.fromWkt(wkt_3d))])

    report = check_count_area_coverage(areas, circle, project=project)

    assert len(report.gaps) == 1
    assert report.overlaps == ()
    # Half of a 15-mile diameter circle (~176.7 sq mi) is ~88.4 sq mi.
    assert 80.0 < report.total_gap_sq_miles < 95.0


def test_reprojects_areas_from_different_crs(project: QgsProject) -> None:
    circle = _make_square_circle()
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    web_mercator = QgsCoordinateReferenceSystem("EPSG:3857")
    transform = QgsCoordinateTransform(wgs84, web_mercator, project)

    west = QgsGeometry.fromWkt(_rect_wkt(0.0, 0.0, 0.1, 0.2))
    east = QgsGeometry.fromWkt(_rect_wkt(0.1, 0.0, 0.2, 0.2))
    west.transform(transform)
    east.transform(transform)

    areas = _make_polygon_layer("Mercator Areas", [("W", west), ("E", east)], crs="EPSG:3857")

    report = check_count_area_coverage(areas, circle, project=project)

    assert not report.has_issues


def test_rejects_non_polygon_layer() -> None:
    circle = _make_square_circle()
    points = QgsVectorLayer("Point?crs=EPSG:4326", "Points", "memory")
    feat = QgsFeature(points.fields())
    feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0.1, 0.1)))
    points.dataProvider().addFeatures([feat])

    with pytest.raises(ValueError, match="polygon layer"):
        check_count_area_coverage(points, circle)


def test_dialog_lists_polygon_layers_and_runs_check(project: QgsProject) -> None:
    circle = _make_square_circle()
    areas = _make_polygon_layer(
        "Count Areas",
        [("West", QgsGeometry.fromWkt(_rect_wkt(0.0, 0.0, 0.1, 0.2)))],
    )
    project.addMapLayer(areas)
    project.addMapLayer(circle)

    dialog = CountAreaCoverageDialog(project=project)

    assert dialog.selected_circle_layer() is circle
    assert dialog.selected_areas_layer() is areas

    dialog._check_button.click()

    assert dialog.last_report is not None
    assert "1 gap" in dialog.status_text
    dialog.close()
    dialog.deleteLater()
