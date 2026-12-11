from __future__ import annotations

from datetime import date
from typing import Any

from qgis.core import (
    QgsCoordinateTransform,
    QgsCsException,
    QgsField,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QMetaType

from qbird.area_coverage import _feature_area_name, _normalize_polygon_geometry
from qbird.core.area_summary import (
    AreaSummary,
    HotspotSummaryItem,
    ObservationSummaryItem,
    build_area_summaries,
)

COUNT_AREA_FIELD = "count_area"


def _validate_polygon_layer(layer: QgsVectorLayer, label: str) -> None:
    if not layer.isValid():
        raise ValueError(f"{label} layer is not valid.")
    if layer.geometryType() != QgsWkbTypes.GeometryType.PolygonGeometry:
        raise ValueError(f"{label} layer must be a polygon layer.")


def _validate_point_layer(layer: QgsVectorLayer, label: str) -> None:
    if not layer.isValid():
        raise ValueError(f"{label} layer is not valid.")
    if layer.geometryType() != QgsWkbTypes.GeometryType.PointGeometry:
        raise ValueError(f"{label} layer must be a point layer.")


def _as_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isNull") and value.isNull():
        return None
    text = str(value).strip()
    return text if text else None


def _as_optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if hasattr(value, "isNull") and value.isNull():
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _extract_area_geometries(areas_layer: QgsVectorLayer) -> list[tuple[str, QgsGeometry]]:
    areas: list[tuple[str, QgsGeometry]] = []
    for feat in areas_layer.getFeatures():
        if not feat.hasGeometry():
            continue
        geom = _normalize_polygon_geometry(feat.geometry())
        if geom.isEmpty():
            continue
        areas.append((_feature_area_name(feat), geom))
    return areas


def _match_point_to_areas(
    point_geom: QgsGeometry,
    prepared_areas: list[tuple[str, Any]],
) -> str | None:
    point_const = point_geom.constGet()
    if point_const is None:
        return None
    for area_name, engine in prepared_areas:
        if engine.intersects(point_const):
            return area_name
    return None


def tag_point_layer_with_areas(
    point_layer: QgsVectorLayer,
    areas_layer: QgsVectorLayer,
    *,
    project: QgsProject | None = None,
    field_name: str = COUNT_AREA_FIELD,
) -> dict[int, str | None]:
    """Tag each feature in point_layer with the name of the count area polygon it falls in.

    Adds `field_name` (QString) to `point_layer` if missing and updates each feature's value.
    Returns a mapping of feature id -> matched count area name (or None if outside all areas).
    """
    _validate_polygon_layer(areas_layer, "Count areas")
    _validate_point_layer(point_layer, point_layer.name() or "Point")

    provider = point_layer.dataProvider()
    if provider is None:
        raise ValueError(f"Layer '{point_layer.name()}' has no data provider.")

    field_idx = point_layer.fields().indexFromName(field_name)
    if field_idx < 0:
        if not provider.addAttributes([QgsField(field_name, QMetaType.Type.QString)]):
            raise ValueError(f"Could not add '{field_name}' field to '{point_layer.name()}'.")
        point_layer.updateFields()
        field_idx = point_layer.fields().indexFromName(field_name)

    areas = _extract_area_geometries(areas_layer)
    prepared_areas: list[tuple[str, Any]] = []
    for area_name, geom in areas:
        engine = QgsGeometry.createGeometryEngine(geom.constGet())
        engine.prepareGeometry()
        prepared_areas.append((area_name, engine))

    target_project = project if project is not None else QgsProject.instance()
    transform: QgsCoordinateTransform | None = None
    if (
        point_layer.crs().isValid()
        and areas_layer.crs().isValid()
        and point_layer.crs() != areas_layer.crs()
    ):
        transform = QgsCoordinateTransform(
            point_layer.crs(),
            areas_layer.crs(),
            target_project,
        )

    assignments: dict[int, str | None] = {}
    attr_updates: dict[int, dict[int, Any]] = {}
    for feat in point_layer.getFeatures():
        matched_area: str | None = None
        if feat.hasGeometry() and not feat.geometry().isEmpty():
            pt_geom = QgsGeometry(feat.geometry())
            if transform is not None:
                try:
                    pt_geom.transform(transform)
                except QgsCsException as exc:
                    raise ValueError(
                        f"Could not transform '{point_layer.name()}' to count areas CRS."
                    ) from exc
            matched_area = _match_point_to_areas(pt_geom, prepared_areas)
        assignments[feat.id()] = matched_area
        attr_updates[feat.id()] = {field_idx: matched_area}

    if attr_updates and not provider.changeAttributeValues(attr_updates):
        raise ValueError(f"Could not update '{field_name}' values on '{point_layer.name()}'.")

    return assignments


def _read_hotspots(
    layer: QgsVectorLayer,
    field_name: str = COUNT_AREA_FIELD,
) -> list[HotspotSummaryItem]:
    field_names = set(layer.fields().names())
    items: list[HotspotSummaryItem] = []
    for feat in layer.getFeatures():
        loc_id = _as_optional_str(feat["loc_id"]) if "loc_id" in field_names else None
        name = _as_optional_str(feat["name"]) if "name" in field_names else None
        species_count = (
            _as_optional_int(feat["species_count"]) if "species_count" in field_names else None
        )
        count_area = _as_optional_str(feat[field_name]) if field_name in field_names else None
        items.append(
            HotspotSummaryItem(
                loc_id=loc_id or str(feat.id()),
                name=name or loc_id or f"Hotspot {feat.id()}",
                species_count=species_count,
                count_area=count_area,
            )
        )
    return items


def _read_observations(
    layer: QgsVectorLayer,
    field_name: str = COUNT_AREA_FIELD,
) -> list[ObservationSummaryItem]:
    field_names = set(layer.fields().names())
    items: list[ObservationSummaryItem] = []
    for feat in layer.getFeatures():
        species = _as_optional_str(feat["species"]) if "species" in field_names else None
        if not species:
            continue
        obs_date = _as_optional_str(feat["obs_date"]) if "obs_date" in field_names else None
        count_area = _as_optional_str(feat[field_name]) if field_name in field_names else None
        items.append(
            ObservationSummaryItem(
                species=species,
                obs_date=obs_date,
                count_area=count_area,
            )
        )
    return items


def summarize_layers_by_area(
    areas_layer: QgsVectorLayer,
    *,
    hotspots_layer: QgsVectorLayer | None = None,
    recent_layer: QgsVectorLayer | None = None,
    notable_layer: QgsVectorLayer | None = None,
    count_date: date | None = None,
    reference_date: date | None = None,
    project: QgsProject | None = None,
    tag_layers: bool = True,
) -> list[AreaSummary]:
    """Tag provided point layers with count areas and build per-area summaries."""
    _validate_polygon_layer(areas_layer, "Count areas")

    area_names = [_feature_area_name(feat) for feat in areas_layer.getFeatures()]
    if not area_names:
        raise ValueError("Count areas layer has no features.")

    hotspots: list[HotspotSummaryItem] = []
    if hotspots_layer is not None:
        _validate_point_layer(hotspots_layer, "Hotspots")
        if tag_layers:
            tag_point_layer_with_areas(hotspots_layer, areas_layer, project=project)
        hotspots = _read_hotspots(hotspots_layer)

    recent_obs: list[ObservationSummaryItem] = []
    if recent_layer is not None:
        _validate_point_layer(recent_layer, "Recent sightings")
        if tag_layers:
            tag_point_layer_with_areas(recent_layer, areas_layer, project=project)
        recent_obs = _read_observations(recent_layer)

    notable_obs: list[ObservationSummaryItem] = []
    if notable_layer is not None:
        _validate_point_layer(notable_layer, "Notable sightings")
        if tag_layers:
            tag_point_layer_with_areas(notable_layer, areas_layer, project=project)
        notable_obs = _read_observations(notable_layer)

    return build_area_summaries(
        area_names,
        hotspots=hotspots,
        recent_observations=recent_obs,
        notable_observations=notable_obs,
        count_date=count_date,
        reference_date=reference_date,
    )
