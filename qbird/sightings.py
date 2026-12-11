from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Literal

from qgis.core import (
    QgsAbstractMetadataBase,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCoordinateTransformContext,
    QgsCsException,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsLayerMetadata,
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
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from qbird.auth import EbirdAuthStorageError, EbirdKeyStore
from qbird.core.birding_schema.ebird_observation_schema import EbirdObservation
from qbird.core.ebird import EBIRD_SITE_URL, EbirdClient, EbirdError
from qbird.core.geo import bbox_center_and_radius_km

SightingsKind = Literal["recent", "notable"]

WGS84_CRS_AUTHID = "EPSG:4326"
EBIRD_ATTRIBUTION_TEXT = "Data from eBird.org"
EBIRD_RIGHTS_TEXT = f"Data from eBird.org ({EBIRD_SITE_URL}) — non-commercial use only."
LAYER_KIND_PROPERTY = "qbird/layer_kind"
RECENT_LAYER_KIND = "recent_sightings"
NOTABLE_LAYER_KIND = "notable_sightings"
RECENT_LAYER_NAME = "eBird Recent Sightings"
NOTABLE_LAYER_NAME = "eBird Notable Sightings"

MIN_BACK_DAYS = 1
MAX_BACK_DAYS = 30
DEFAULT_BACK_DAYS = 7


def _layer_meta_for_kind(kind: SightingsKind) -> tuple[str, str]:
    if kind == "notable":
        return NOTABLE_LAYER_NAME, NOTABLE_LAYER_KIND
    return RECENT_LAYER_NAME, RECENT_LAYER_KIND


def build_sightings_layer(
    observations: Sequence[EbirdObservation],
    *,
    kind: SightingsKind,
) -> QgsVectorLayer:
    """Build an in-memory WGS84 point layer from eBird observations with attribution."""
    layer_name, layer_kind = _layer_meta_for_kind(kind)
    layer = QgsVectorLayer(f"Point?crs={WGS84_CRS_AUTHID}", layer_name, "memory")
    provider = layer.dataProvider()
    if provider is None:
        raise RuntimeError("Could not create in-memory vector layer provider.")

    provider.addAttributes(
        [
            QgsField("species", QMetaType.Type.QString),
            QgsField("sci_name", QMetaType.Type.QString),
            QgsField("species_code", QMetaType.Type.QString),
            QgsField("count", QMetaType.Type.Int),
            QgsField("obs_date", QMetaType.Type.QString),
            QgsField("location", QMetaType.Type.QString),
            QgsField("loc_id", QMetaType.Type.QString),
            QgsField("sub_id", QMetaType.Type.QString),
            QgsField("confirmed", QMetaType.Type.Bool),
        ]
    )
    layer.updateFields()

    fields = layer.fields()
    features: list[QgsFeature] = []
    for obs in observations:
        feature = QgsFeature(fields)
        feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(obs.lng, obs.lat)))
        feature.setAttributes(
            [
                obs.comName,
                obs.sciName,
                obs.speciesCode,
                obs.howMany,
                obs.obsDt,
                obs.locName,
                obs.locId,
                obs.subId,
                obs.obsValid,
            ]
        )
        features.append(feature)

    if features:
        provider.addFeatures(features)
        layer.updateExtents()

    layer.setCustomProperty(LAYER_KIND_PROPERTY, layer_kind)
    layer.serverProperties().setAttribution(EBIRD_ATTRIBUTION_TEXT)
    layer.serverProperties().setAttributionUrl(EBIRD_SITE_URL)

    metadata = QgsLayerMetadata()
    metadata.setTitle(layer_name)
    metadata.setRights([EBIRD_RIGHTS_TEXT])
    metadata.addLink(QgsAbstractMetadataBase.Link("eBird.org", "WWW:LINK", EBIRD_SITE_URL))
    layer.setMetadata(metadata)

    return layer


def replace_project_layer(
    project: QgsProject,
    layer: QgsVectorLayer,
    *,
    layer_kind: str,
) -> QgsVectorLayer:
    """Replace any existing QBird layer of the same kind in the project with the new layer."""
    existing_ids = [
        existing.id()
        for existing in project.mapLayers().values()
        if existing.customProperty(LAYER_KIND_PROPERTY) == layer_kind
    ]
    if existing_ids:
        project.removeMapLayers(existing_ids)
    project.addMapLayer(layer)
    return layer


def query_params_from_extent(
    extent: QgsRectangle,
    source_crs: QgsCoordinateReferenceSystem,
    *,
    transform_context: QgsCoordinateTransformContext,
) -> tuple[float, float, float]:
    """Convert a map extent in source_crs to WGS84 (lat, lng, dist_km)."""
    if extent.isEmpty():
        raise ValueError("The current map view has an empty extent.")

    wgs84 = QgsCoordinateReferenceSystem(WGS84_CRS_AUTHID)
    if source_crs.isValid() and source_crs != wgs84:
        transform = QgsCoordinateTransform(source_crs, wgs84, transform_context)
        try:
            wgs84_extent = transform.transformBoundingBox(extent)
        except QgsCsException as exc:
            raise ValueError("Could not transform the current map view to WGS84.") from exc
    else:
        wgs84_extent = extent

    return bbox_center_and_radius_km(
        wgs84_extent.yMinimum(),
        wgs84_extent.xMinimum(),
        wgs84_extent.yMaximum(),
        wgs84_extent.xMaximum(),
    )


def polygon_geometry_wgs84(
    layer: QgsVectorLayer,
    *,
    transform_context: QgsCoordinateTransformContext,
) -> QgsGeometry:
    """Return combined WGS84 geometry of selected (or all) features in a polygon layer."""
    features = (
        list(layer.selectedFeatures())
        if layer.selectedFeatureCount() > 0
        else list(layer.getFeatures())
    )
    geometries: list[QgsGeometry] = []
    for feat in features:
        if not feat.hasGeometry() or feat.geometry().isEmpty():
            continue
        geom = QgsGeometry(feat.geometry())
        if not geom.isGeosValid():
            geom = geom.makeValid()
        if not geom.isEmpty():
            geometries.append(geom)
    if not geometries:
        raise ValueError(f"Polygon layer '{layer.name()}' contains no geometry.")

    combined = QgsGeometry.unaryUnion(geometries)
    if combined.isEmpty():
        raise ValueError(f"Polygon layer '{layer.name()}' contains no valid polygon geometry.")

    wgs84 = QgsCoordinateReferenceSystem(WGS84_CRS_AUTHID)
    if layer.crs().isValid() and layer.crs() != wgs84:
        transform = QgsCoordinateTransform(layer.crs(), wgs84, transform_context)
        try:
            combined.transform(transform)
        except QgsCsException as exc:
            raise ValueError(
                f"Could not transform polygon layer '{layer.name()}' to WGS84."
            ) from exc

    return combined


def filter_observations_in_geometry(
    observations: Sequence[EbirdObservation],
    geometry_wgs84: QgsGeometry,
) -> list[EbirdObservation]:
    """Keep only observations whose WGS84 point falls within or on geometry_wgs84."""
    result: list[EbirdObservation] = []
    for obs in observations:
        point_geom = QgsGeometry.fromPointXY(QgsPointXY(obs.lng, obs.lat))
        if geometry_wgs84.intersects(point_geom):
            result.append(obs)
    return result


def polygon_layers_in_project(project: QgsProject) -> list[QgsVectorLayer]:
    """Return all polygon vector layers currently loaded in the project."""
    layers: list[QgsVectorLayer] = []
    for layer in project.mapLayers().values():
        if (
            isinstance(layer, QgsVectorLayer)
            and layer.geometryType() == QgsWkbTypes.PolygonGeometry
        ):
            layers.append(layer)
    return layers


class SightingsDialog(QDialog):  # type: ignore[misc]
    """Dialog for choosing days back and area when loading eBird sightings."""

    def __init__(
        self,
        *,
        kind: SightingsKind,
        polygon_layers: Sequence[QgsVectorLayer],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._polygon_layers = list(polygon_layers)

        title = (
            "Load Notable eBird Sightings" if kind == "notable" else "Load Recent eBird Sightings"
        )
        self.setWindowTitle(title)
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)

        days_row = QHBoxLayout()
        days_label = QLabel("Days back (1–30):")
        self._days_spin = QSpinBox()
        self._days_spin.setRange(MIN_BACK_DAYS, MAX_BACK_DAYS)
        self._days_spin.setValue(DEFAULT_BACK_DAYS)
        days_row.addWidget(days_label)
        days_row.addWidget(self._days_spin)
        days_row.addStretch()
        layout.addLayout(days_row)

        self._view_radio = QRadioButton("Current map view")
        self._view_radio.setChecked(True)
        layout.addWidget(self._view_radio)

        self._polygon_radio = QRadioButton("Polygon layer:")
        layout.addWidget(self._polygon_radio)

        self._polygon_combo = QComboBox()
        for layer in self._polygon_layers:
            self._polygon_combo.addItem(layer.name())
        has_polygons = len(self._polygon_layers) > 0
        self._polygon_radio.setEnabled(has_polygons)
        self._polygon_combo.setEnabled(False)
        self._polygon_radio.toggled.connect(self._polygon_combo.setEnabled)
        layout.addWidget(self._polygon_combo)

        attribution = QLabel(
            f'Data from <a href="{EBIRD_SITE_URL}">eBird.org</a> — non-commercial use only.'
        )
        attribution.setWordWrap(True)
        attribution.setOpenExternalLinks(True)
        layout.addWidget(attribution)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @property
    def back_days(self) -> int:
        return int(self._days_spin.value())

    @property
    def use_polygon(self) -> bool:
        return bool(self._polygon_radio.isChecked() and self._polygon_layers)

    @property
    def selected_polygon_layer(self) -> QgsVectorLayer | None:
        if not self.use_polygon:
            return None
        index = self._polygon_combo.currentIndex()
        if 0 <= index < len(self._polygon_layers):
            return self._polygon_layers[index]
        return None


def _show_warning(parent: QWidget | None, title: str, message: str) -> None:
    QMessageBox.warning(parent, title, message)


def load_sightings(
    *,
    kind: SightingsKind,
    back_days: int,
    client: EbirdClient,
    project: QgsProject,
    extent: QgsRectangle | None = None,
    extent_crs: QgsCoordinateReferenceSystem | None = None,
    polygon_layer: QgsVectorLayer | None = None,
) -> QgsVectorLayer:
    """Fetch recent or notable sightings and replace the corresponding in-memory project layer."""
    transform_context = project.transformContext()
    filter_geom: QgsGeometry | None = None

    if polygon_layer is not None:
        filter_geom = polygon_geometry_wgs84(polygon_layer, transform_context=transform_context)
        bbox = filter_geom.boundingBox()
        lat, lng, dist_km = bbox_center_and_radius_km(
            bbox.yMinimum(),
            bbox.xMinimum(),
            bbox.yMaximum(),
            bbox.xMaximum(),
        )
    elif extent is not None and extent_crs is not None:
        lat, lng, dist_km = query_params_from_extent(
            extent,
            extent_crs,
            transform_context=transform_context,
        )
    else:
        raise ValueError("Either a map view extent or a polygon layer is required.")

    if kind == "notable":
        observations = client.fetch_recent_notable_observations(
            lat,
            lng,
            dist_km=dist_km,
            back_days=back_days,
        )
    else:
        observations = client.fetch_recent_observations(
            lat,
            lng,
            dist_km=dist_km,
            back_days=back_days,
        )

    if filter_geom is not None:
        observations = filter_observations_in_geometry(observations, filter_geom)

    _, layer_kind = _layer_meta_for_kind(kind)
    layer = build_sightings_layer(observations, kind=kind)
    return replace_project_layer(project, layer, layer_kind=layer_kind)


def run_sightings_action(
    iface: Any,
    *,
    kind: SightingsKind,
    key_store: EbirdKeyStore | None = None,
    client_factory: Callable[[str], EbirdClient] = EbirdClient,
    project: QgsProject | None = None,
) -> QgsVectorLayer | None:
    """Interactive entry point for QBird's Load Recent/Notable Sightings actions."""
    parent = iface.mainWindow()
    store = key_store if key_store is not None else EbirdKeyStore()
    try:
        api_key = store.get_key()
    except EbirdAuthStorageError as exc:
        _show_warning(parent, "QBird", str(exc))
        return None

    if not api_key:
        _show_warning(
            parent,
            "QBird",
            "No eBird API key is configured. Open QBird Settings to add your key first.",
        )
        return None

    active_project = project if project is not None else QgsProject.instance()
    if active_project is None:
        return None

    dialog = SightingsDialog(
        kind=kind,
        polygon_layers=polygon_layers_in_project(active_project),
        parent=parent,
    )
    if dialog.exec_() != QDialog.Accepted:
        return None

    try:
        client = client_factory(api_key)
        if dialog.selected_polygon_layer is not None:
            return load_sightings(
                kind=kind,
                back_days=dialog.back_days,
                client=client,
                project=active_project,
                polygon_layer=dialog.selected_polygon_layer,
            )
        canvas = iface.mapCanvas()
        return load_sightings(
            kind=kind,
            back_days=dialog.back_days,
            client=client,
            project=active_project,
            extent=canvas.extent(),
            extent_crs=canvas.mapSettings().destinationCrs(),
        )
    except (EbirdError, ValueError) as exc:
        _show_warning(parent, "QBird", str(exc))
        return None
