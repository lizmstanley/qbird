from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from qgis.core import (
    QgsAbstractMetadataBase,
    QgsAction,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QMetaType
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from qbird.core.birding_schema.ebird_hotspot_schema import EbirdHotspot
from qbird.core.ebird import EBIRD_SITE_URL, EbirdClient
from qbird.core.geo import (
    BoundingBox,
    deduplicate_hotspots,
    hotspot_ebird_url,
    plan_geo_queries,
)

HOTSPOTS_LAYER_NAME = "eBird Hotspots"
LAYER_KIND_PROPERTY = "qbird/layer_kind"
HOTSPOTS_LAYER_KIND = "ebird_hotspots"
EBIRD_ATTRIBUTION_TEXT = "Data from eBird.org"
EBIRD_RIGHTS_TEXT = f"Data from eBird ({EBIRD_SITE_URL}) — non-commercial use only."

_WGS84_CRS = QgsCoordinateReferenceSystem("EPSG:4326")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def transform_extent_to_wgs84(
    extent: QgsRectangle,
    source_crs: QgsCoordinateReferenceSystem,
    project: QgsProject | None = None,
) -> BoundingBox:
    """Transform a QGIS rectangle into a clamped WGS84 BoundingBox."""
    if extent.isEmpty():
        raise ValueError("The current map view has an empty extent.")

    wgs84_extent = extent
    if source_crs.isValid() and source_crs != _WGS84_CRS:
        proj = project if project is not None else QgsProject.instance()
        transform = QgsCoordinateTransform(source_crs, _WGS84_CRS, proj)
        try:
            wgs84_extent = transform.transformBoundingBox(extent)
        except QgsCsException as exc:
            raise ValueError(
                "Could not convert the current map view to WGS84 coordinates."
            ) from exc

    return BoundingBox(
        min_lat=_clamp(wgs84_extent.yMinimum(), -90.0, 90.0),
        max_lat=_clamp(wgs84_extent.yMaximum(), -90.0, 90.0),
        min_lng=_clamp(wgs84_extent.xMinimum(), -180.0, 180.0),
        max_lng=_clamp(wgs84_extent.xMaximum(), -180.0, 180.0),
    )


def collect_polygon_geometry_wgs84(
    layer: QgsVectorLayer,
    project: QgsProject | None = None,
) -> tuple[QgsGeometry, BoundingBox]:
    """Return the unioned WGS84 polygon geometry and bounding box for a polygon layer."""
    if layer.geometryType() != QgsWkbTypes.PolygonGeometry:
        raise ValueError("Selected layer is not a polygon layer.")

    features = (
        layer.selectedFeatures() if layer.selectedFeatureCount() > 0 else list(layer.getFeatures())
    )
    geoms: list[QgsGeometry] = []
    source_crs = layer.crs()
    transform: QgsCoordinateTransform | None = None
    if source_crs.isValid() and source_crs != _WGS84_CRS:
        proj = project if project is not None else QgsProject.instance()
        transform = QgsCoordinateTransform(source_crs, _WGS84_CRS, proj)

    for feature in features:
        geom = feature.geometry()
        if geom is None or geom.isEmpty():
            continue
        geom_copy = QgsGeometry(geom)
        if transform is not None:
            try:
                geom_copy.transform(transform)
            except QgsCsException as exc:
                raise ValueError(
                    "Could not convert the selected polygon geometry to WGS84 coordinates."
                ) from exc
        geoms.append(geom_copy)

    if not geoms:
        raise ValueError("The selected polygon layer has no polygon features.")

    unioned = QgsGeometry.unaryUnion(geoms)
    if unioned is None or unioned.isEmpty():
        raise ValueError("Could not build a valid polygon geometry from the selected layer.")

    rect = unioned.boundingBox()
    bbox = BoundingBox(
        min_lat=_clamp(rect.yMinimum(), -90.0, 90.0),
        max_lat=_clamp(rect.yMaximum(), -90.0, 90.0),
        min_lng=_clamp(rect.xMinimum(), -180.0, 180.0),
        max_lng=_clamp(rect.xMaximum(), -180.0, 180.0),
    )
    return unioned, bbox


def fetch_hotspots_for_bbox(client: EbirdClient, bbox: BoundingBox) -> list[EbirdHotspot]:
    """Fetch and deduplicate eBird hotspots covering a WGS84 bounding box."""
    circles = plan_geo_queries(bbox)
    raw: list[EbirdHotspot] = []
    for circle in circles:
        raw.extend(client.fetch_nearby_hotspots(circle.lat, circle.lng, dist_km=circle.dist_km))
    return deduplicate_hotspots(raw)


def filter_hotspots_in_bbox(
    hotspots: Sequence[EbirdHotspot], bbox: BoundingBox
) -> list[EbirdHotspot]:
    """Return only hotspots whose coordinates lie within bbox."""
    return [h for h in hotspots if bbox.contains(h.lat, h.lng)]


def filter_hotspots_in_geometry(
    hotspots: Sequence[EbirdHotspot], geometry: QgsGeometry
) -> list[EbirdHotspot]:
    """Return only hotspots whose coordinates lie inside or on the boundary of geometry."""
    engine = QgsGeometry.createGeometryEngine(geometry.constGet())
    engine.prepareGeometry()
    kept: list[EbirdHotspot] = []
    for hotspot in hotspots:
        point_geom = QgsGeometry.fromPointXY(QgsPointXY(hotspot.lng, hotspot.lat))
        if engine.intersects(point_geom.constGet()):
            kept.append(hotspot)
    return kept


def build_hotspots_layer(
    hotspots: Sequence[EbirdHotspot],
    *,
    layer_name: str = HOTSPOTS_LAYER_NAME,
) -> QgsVectorLayer:
    """Build an in-memory WGS84 point layer for eBird hotspots with attribution and links."""
    layer = QgsVectorLayer("Point?crs=EPSG:4326", layer_name, "memory")
    provider = layer.dataProvider()
    provider.addAttributes(
        [
            QgsField("loc_id", QMetaType.Type.QString),
            QgsField("name", QMetaType.Type.QString),
            QgsField("species_count", QMetaType.Type.Int),
            QgsField("latest_obs", QMetaType.Type.QString),
            QgsField("ebird_url", QMetaType.Type.QString),
        ]
    )
    layer.updateFields()

    fields = layer.fields()
    features: list[QgsFeature] = []
    for hotspot in hotspots:
        feature = QgsFeature(fields)
        feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(hotspot.lng, hotspot.lat)))
        feature.setAttributes(
            [
                hotspot.locId,
                hotspot.locName,
                hotspot.numSpeciesAllTime,
                hotspot.latestObsDt,
                hotspot_ebird_url(hotspot.locId),
            ]
        )
        features.append(feature)

    if features:
        provider.addFeatures(features)
    layer.updateExtents()

    layer.setCustomProperty(LAYER_KIND_PROPERTY, HOTSPOTS_LAYER_KIND)
    layer.serverProperties().setAttribution(EBIRD_ATTRIBUTION_TEXT)
    layer.serverProperties().setAttributionUrl(EBIRD_SITE_URL)

    metadata = layer.metadata()
    metadata.setRights([EBIRD_RIGHTS_TEXT])
    metadata.addLink(QgsAbstractMetadataBase.Link("eBird.org", "WWW:LINK", EBIRD_SITE_URL))
    layer.setMetadata(metadata)

    layer.actions().addAction(
        QgsAction.OpenUrl,
        "Open hotspot on eBird.org",
        '[% "ebird_url" %]',
    )
    return layer


def replace_hotspots_layer(
    layer: QgsVectorLayer,
    project: QgsProject | None = None,
) -> QgsVectorLayer:
    """Replace any existing QBird hotspots layer in the project with the new layer."""
    proj = project if project is not None else QgsProject.instance()
    existing_ids = [
        existing.id()
        for existing in proj.mapLayers().values()
        if existing.customProperty(LAYER_KIND_PROPERTY) == HOTSPOTS_LAYER_KIND
    ]
    if existing_ids:
        proj.removeMapLayers(existing_ids)
    proj.addMapLayer(layer)
    return layer


def load_hotspots_for_map_view(
    iface: Any,
    client: EbirdClient,
    project: QgsProject | None = None,
) -> QgsVectorLayer:
    """Fetch eBird hotspots for the current map canvas view and replace the hotspots layer."""
    canvas = iface.mapCanvas()
    extent = canvas.extent()
    crs = canvas.mapSettings().destinationCrs()
    bbox = transform_extent_to_wgs84(extent, crs, project=project)
    hotspots = filter_hotspots_in_bbox(fetch_hotspots_for_bbox(client, bbox), bbox)
    layer = build_hotspots_layer(hotspots)
    return replace_hotspots_layer(layer, project=project)


def load_hotspots_for_polygon_layer(
    polygon_layer: QgsVectorLayer,
    client: EbirdClient,
    project: QgsProject | None = None,
) -> QgsVectorLayer:
    """Fetch eBird hotspots inside a polygon layer and replace the hotspots layer."""
    geometry, bbox = collect_polygon_geometry_wgs84(polygon_layer, project=project)
    hotspots = filter_hotspots_in_geometry(fetch_hotspots_for_bbox(client, bbox), geometry)
    layer = build_hotspots_layer(hotspots)
    return replace_hotspots_layer(layer, project=project)


def list_polygon_layers(project: QgsProject | None = None) -> list[QgsVectorLayer]:
    """Return all polygon vector layers currently loaded in the QGIS project."""
    proj = project if project is not None else QgsProject.instance()
    return [
        layer
        for layer in proj.mapLayers().values()
        if isinstance(layer, QgsVectorLayer) and layer.geometryType() == QgsWkbTypes.PolygonGeometry
    ]


class LoadHotspotsDialog(QDialog):  # type: ignore[misc]
    """Dialog for choosing whether to load eBird hotspots for the map view or a polygon layer."""

    def __init__(
        self,
        parent: QWidget | None = None,
        project: QgsProject | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Load eBird Hotspots")
        self._polygon_layers = list_polygon_layers(project=project)

        layout = QVBoxLayout(self)

        self._map_view_radio = QRadioButton("Current map view", self)
        self._map_view_radio.setChecked(True)
        layout.addWidget(self._map_view_radio)

        self._polygon_radio = QRadioButton("Inside polygon layer:", self)
        layout.addWidget(self._polygon_radio)

        self._layer_combo = QComboBox(self)
        for layer in self._polygon_layers:
            self._layer_combo.addItem(layer.name(), layer)
        if not self._polygon_layers:
            self._polygon_radio.setEnabled(False)
            self._layer_combo.addItem("(No polygon layers in project)", None)
        self._layer_combo.setEnabled(False)
        layout.addWidget(self._layer_combo)

        self._polygon_radio.toggled.connect(self._layer_combo.setEnabled)

        attribution = QLabel(
            f'Hotspot data from <a href="{EBIRD_SITE_URL}">eBird.org</a> '
            "(in-memory layer, current session only).",
            self,
        )
        attribution.setOpenExternalLinks(True)
        attribution.setWordWrap(True)
        layout.addWidget(attribution)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.button(QDialogButtonBox.Ok).setText("Load Hotspots")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_polygon_layer(self) -> QgsVectorLayer | None:
        """Return the chosen polygon layer, or None when 'Current map view' is selected."""
        if not self._polygon_radio.isChecked():
            return None
        data = self._layer_combo.currentData()
        return data if isinstance(data, QgsVectorLayer) else None
