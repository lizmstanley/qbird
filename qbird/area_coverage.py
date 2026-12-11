from __future__ import annotations

from dataclasses import dataclass

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsDistanceArea,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QMetaType

SQ_METERS_PER_SQ_MILE = 2_589_988.110336
SQ_METERS_PER_SQ_KM = 1_000_000.0
MIN_ISSUE_AREA_SQ_METERS = 1e-2
_AREA_NAME_FIELDS = ("Name", "name", "code", "label", "AREA", "area", "ID", "id")


@dataclass(frozen=True)
class CoverageIssue:
    issue_type: str  # "gap" or "overlap"
    areas: str
    geometry: QgsGeometry
    area_sq_miles: float
    area_sq_km: float


@dataclass(frozen=True)
class CoverageReport:
    gaps: tuple[CoverageIssue, ...]
    overlaps: tuple[CoverageIssue, ...]
    total_gap_sq_miles: float
    total_overlap_sq_miles: float
    summary: str
    issues_layer: QgsVectorLayer | None = None

    @property
    def has_issues(self) -> bool:
        return bool(self.gaps or self.overlaps)


def _validate_polygon_layer(layer: QgsVectorLayer, label: str) -> None:
    if not layer.isValid():
        raise ValueError(f"{label} layer is not valid.")
    if layer.geometryType() != QgsWkbTypes.GeometryType.PolygonGeometry:
        raise ValueError(f"{label} layer must be a polygon layer.")


def _normalize_polygon_geometry(geom: QgsGeometry) -> QgsGeometry:
    """Drop Z/M dimensions and repair invalid polygon geometries (common in KML exports)."""
    cleaned = QgsGeometry(geom)
    if cleaned.isEmpty():
        return cleaned
    geom_mut = cleaned.get()
    if geom_mut is not None and (geom_mut.is3D() or geom_mut.isMeasure()):
        geom_mut.dropZValue()
        geom_mut.dropMValue()
    if not cleaned.isGeosValid():
        repaired = cleaned.makeValid()
        if not repaired.isEmpty():
            cleaned = repaired
    return cleaned


def _extract_polygon_parts(geom: QgsGeometry) -> list[QgsGeometry]:
    """Return individual polygon geometries, filtering out lines/points from touch intersections."""
    if geom.isEmpty():
        return []
    geom_type = geom.type()
    if geom_type == QgsWkbTypes.GeometryType.PolygonGeometry:
        if geom.isMultipart():
            return [
                QgsGeometry.fromPolygonXY(poly)
                for poly in geom.asMultiPolygon()
                if poly and len(poly[0]) >= 4
            ]
        return [geom]
    if geom.wkbType() == QgsWkbTypes.Type.GeometryCollection:
        parts: list[QgsGeometry] = []
        for sub in geom.asGeometryCollection():
            parts.extend(_extract_polygon_parts(sub))
        return parts
    return []


def _feature_area_name(feature: QgsFeature) -> str:
    field_names = set(feature.fields().names())
    for candidate in _AREA_NAME_FIELDS:
        if candidate in field_names:
            value = feature[candidate]
            if value is not None and str(value).strip():
                return str(value).strip()
    return f"Area {feature.id()}"


def _build_distance_area(
    crs: QgsCoordinateReferenceSystem,
    project: QgsProject | None,
) -> QgsDistanceArea:
    da = QgsDistanceArea()
    da.setSourceCrs(crs, (project or QgsProject.instance()).transformContext())
    ellipsoid = (project or QgsProject.instance()).ellipsoid()
    if not ellipsoid or ellipsoid.upper() == "NONE":
        ellipsoid = "WGS84"
    da.setEllipsoid(ellipsoid)
    return da


def _measure_sq_meters(da: QgsDistanceArea, geom: QgsGeometry) -> float:
    if geom.isEmpty():
        return 0.0
    area = float(da.measureArea(geom))
    return max(0.0, area)


def _format_size(sq_miles: float) -> str:
    if sq_miles < 0.01:
        return f"{sq_miles:.4f} sq mi"
    return f"{sq_miles:.2f} sq mi"


def format_coverage_summary(
    gap_count: int,
    total_gap_sq_miles: float,
    overlap_count: int,
    total_overlap_sq_miles: float,
) -> str:
    if gap_count == 0 and overlap_count == 0:
        return "No gaps or overlaps found. Count areas cover the circle cleanly."
    parts: list[str] = []
    if gap_count > 0:
        noun = "gap" if gap_count == 1 else "gaps"
        parts.append(f"{gap_count} {noun} ({_format_size(total_gap_sq_miles)})")
    if overlap_count > 0:
        noun = "overlap" if overlap_count == 1 else "overlaps"
        parts.append(f"{overlap_count} {noun} ({_format_size(total_overlap_sq_miles)})")
    return "Found " + " and ".join(parts) + "."


def create_coverage_issues_layer(
    issues: list[CoverageIssue],
    crs: QgsCoordinateReferenceSystem,
    *,
    layer_name: str = "Count Area Coverage Issues",
) -> QgsVectorLayer:
    crs_auth = crs.authid() if crs.isValid() and crs.authid() else "EPSG:4326"
    layer = QgsVectorLayer(f"Polygon?crs={crs_auth}", layer_name, "memory")
    if crs.isValid():
        layer.setCrs(crs)
    provider = layer.dataProvider()
    provider.addAttributes(
        [
            QgsField("issue_type", QMetaType.Type.QString),
            QgsField("areas", QMetaType.Type.QString),
            QgsField("area_sq_mi", QMetaType.Type.Double),
            QgsField("area_sq_km", QMetaType.Type.Double),
        ]
    )
    layer.updateFields()

    features: list[QgsFeature] = []
    for issue in issues:
        feat = QgsFeature(layer.fields())
        feat.setGeometry(issue.geometry)
        feat.setAttributes(
            [
                issue.issue_type,
                issue.areas,
                issue.area_sq_miles,
                issue.area_sq_km,
            ]
        )
        features.append(feat)
    if features:
        provider.addFeatures(features)
    layer.updateExtents()
    return layer


def check_count_area_coverage(
    areas_layer: QgsVectorLayer,
    circle_layer: QgsVectorLayer,
    *,
    project: QgsProject | None = None,
    add_layer_to_project: bool = True,
    layer_name: str | None = None,
) -> CoverageReport:
    """Clip count areas to the circle and report gaps and overlaps."""
    _validate_polygon_layer(areas_layer, "Count areas")
    _validate_polygon_layer(circle_layer, "Count circle")

    target_project = project if project is not None else QgsProject.instance()
    circle_crs = circle_layer.crs()
    areas_crs = areas_layer.crs()

    circle_geoms: list[QgsGeometry] = []
    for feat in circle_layer.getFeatures():
        if not feat.hasGeometry():
            continue
        norm = _normalize_polygon_geometry(feat.geometry())
        if not norm.isEmpty():
            circle_geoms.append(norm)
    if not circle_geoms:
        raise ValueError("Count circle layer has no polygon geometries.")

    circle_union = (
        circle_geoms[0] if len(circle_geoms) == 1 else QgsGeometry.unaryUnion(circle_geoms)
    )
    circle_union = _normalize_polygon_geometry(circle_union)

    transform: QgsCoordinateTransform | None = None
    if areas_crs.isValid() and circle_crs.isValid() and areas_crs != circle_crs:
        transform = QgsCoordinateTransform(areas_crs, circle_crs, target_project)

    clipped_areas: list[tuple[str, QgsGeometry]] = []
    for feat in areas_layer.getFeatures():
        if not feat.hasGeometry():
            continue
        geom = _normalize_polygon_geometry(feat.geometry())
        if geom.isEmpty():
            continue
        if transform is not None:
            geom.transform(transform)
            geom = _normalize_polygon_geometry(geom)
        clipped = geom.intersection(circle_union)
        poly_parts = _extract_polygon_parts(clipped)
        if not poly_parts:
            continue
        combined = poly_parts[0] if len(poly_parts) == 1 else QgsGeometry.unaryUnion(poly_parts)
        clipped_areas.append((_feature_area_name(feat), combined))

    da = _build_distance_area(circle_crs, target_project)

    # Gaps: circle land in no area
    if clipped_areas:
        areas_union = (
            clipped_areas[0][1]
            if len(clipped_areas) == 1
            else QgsGeometry.unaryUnion([g for _, g in clipped_areas])
        )
        gap_geom = circle_union.difference(areas_union)
    else:
        gap_geom = circle_union

    gaps: list[CoverageIssue] = []
    total_gap_sq_m = 0.0
    for part in _extract_polygon_parts(gap_geom):
        sq_m = _measure_sq_meters(da, part)
        if sq_m < MIN_ISSUE_AREA_SQ_METERS:
            continue
        total_gap_sq_m += sq_m
        gaps.append(
            CoverageIssue(
                issue_type="gap",
                areas="",
                geometry=part,
                area_sq_miles=sq_m / SQ_METERS_PER_SQ_MILE,
                area_sq_km=sq_m / SQ_METERS_PER_SQ_KM,
            )
        )

    # Overlaps: land in two or more areas
    overlaps: list[CoverageIssue] = []
    overlap_geoms_for_total: list[QgsGeometry] = []
    for i in range(len(clipped_areas)):
        name_i, geom_i = clipped_areas[i]
        bbox_i = geom_i.boundingBox()
        for j in range(i + 1, len(clipped_areas)):
            name_j, geom_j = clipped_areas[j]
            if not bbox_i.intersects(geom_j.boundingBox()):
                continue
            inter = geom_i.intersection(geom_j)
            for part in _extract_polygon_parts(inter):
                sq_m = _measure_sq_meters(da, part)
                if sq_m < MIN_ISSUE_AREA_SQ_METERS:
                    continue
                overlap_geoms_for_total.append(part)
                overlaps.append(
                    CoverageIssue(
                        issue_type="overlap",
                        areas=f"{name_i}, {name_j}",
                        geometry=part,
                        area_sq_miles=sq_m / SQ_METERS_PER_SQ_MILE,
                        area_sq_km=sq_m / SQ_METERS_PER_SQ_KM,
                    )
                )

    if overlap_geoms_for_total:
        overlap_union = (
            overlap_geoms_for_total[0]
            if len(overlap_geoms_for_total) == 1
            else QgsGeometry.unaryUnion(overlap_geoms_for_total)
        )
        total_overlap_sq_m = _measure_sq_meters(da, overlap_union)
    else:
        total_overlap_sq_m = 0.0

    total_gap_sq_mi = total_gap_sq_m / SQ_METERS_PER_SQ_MILE
    total_overlap_sq_mi = total_overlap_sq_m / SQ_METERS_PER_SQ_MILE
    summary = format_coverage_summary(
        len(gaps),
        total_gap_sq_mi,
        len(overlaps),
        total_overlap_sq_mi,
    )

    all_issues = [*gaps, *overlaps]
    issues_layer: QgsVectorLayer | None = None
    if all_issues:
        out_name = layer_name or f"Coverage Issues ({areas_layer.name()})"
        issues_layer = create_coverage_issues_layer(all_issues, circle_crs, layer_name=out_name)
        if add_layer_to_project:
            target_project.addMapLayer(issues_layer)

    return CoverageReport(
        gaps=tuple(gaps),
        overlaps=tuple(overlaps),
        total_gap_sq_miles=total_gap_sq_mi,
        total_overlap_sq_miles=total_overlap_sq_mi,
        summary=summary,
        issues_layer=issues_layer,
    )
