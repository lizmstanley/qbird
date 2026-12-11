from __future__ import annotations

from typing import Any

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)

from qbird.core.birding_schema.ebird_hotspot_schema import EbirdHotspot
from qbird.core.ebird import EBIRD_SITE_URL
from qbird.hotspots import (
    EBIRD_ATTRIBUTION_TEXT,
    HOTSPOTS_LAYER_KIND,
    HOTSPOTS_LAYER_NAME,
    LAYER_KIND_PROPERTY,
    LoadHotspotsDialog,
    build_hotspots_layer,
    load_hotspots_for_map_view,
    load_hotspots_for_polygon_layer,
    replace_hotspots_layer,
)


class FakeClient:
    def __init__(self, hotspots: list[EbirdHotspot]) -> None:
        self._hotspots = hotspots
        self.calls: list[tuple[float, float, float]] = []

    def fetch_nearby_hotspots(
        self, lat: float, lng: float, *, dist_km: float = 25.0
    ) -> list[EbirdHotspot]:
        self.calls.append((lat, lng, dist_km))
        return list(self._hotspots)


class FakeMapSettings:
    def __init__(self, crs: QgsCoordinateReferenceSystem) -> None:
        self._crs = crs

    def destinationCrs(self) -> QgsCoordinateReferenceSystem:
        return self._crs


class FakeCanvas:
    def __init__(self, extent: QgsRectangle, crs: QgsCoordinateReferenceSystem) -> None:
        self._extent = extent
        self._settings = FakeMapSettings(crs)

    def extent(self) -> QgsRectangle:
        return self._extent

    def mapSettings(self) -> FakeMapSettings:
        return self._settings


class FakeMapIface:
    def __init__(self, extent: QgsRectangle, crs: QgsCoordinateReferenceSystem) -> None:
        self._canvas = FakeCanvas(extent, crs)

    def mapCanvas(self) -> FakeCanvas:
        return self._canvas


def _make_polygon_layer(
    rings: list[list[tuple[float, float]]],
    *,
    crs: str = "EPSG:4326",
    name: str = "Area",
) -> QgsVectorLayer:
    layer = QgsVectorLayer(f"Polygon?crs={crs}", name, "memory")
    provider = layer.dataProvider()
    features: list[QgsFeature] = []
    for ring in rings:
        feature = QgsFeature()
        feature.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in ring]]))
        features.append(feature)
    provider.addFeatures(features)
    layer.updateExtents()
    return layer


def test_build_hotspots_layer_fields_attribution_and_links() -> None:
    hotspots = [
        EbirdHotspot(
            locId="L109516",
            locName="Sapsucker Woods",
            lat=42.4797,
            lng=-76.4508,
            numSpeciesAllTime=245,
            latestObsDt="2026-04-10 08:15",
        ),
        EbirdHotspot(
            locId="L999999",
            locName="Quiet Marsh",
            lat=42.45,
            lng=-76.50,
            numSpeciesAllTime=None,
            latestObsDt=None,
        ),
    ]

    layer = build_hotspots_layer(hotspots)

    assert layer.name() == HOTSPOTS_LAYER_NAME
    assert layer.providerType() == "memory"
    assert layer.crs().authid() == "EPSG:4326"
    assert layer.customProperty(LAYER_KIND_PROPERTY) == HOTSPOTS_LAYER_KIND
    assert layer.serverProperties().attribution() == EBIRD_ATTRIBUTION_TEXT
    assert layer.serverProperties().attributionUrl() == EBIRD_SITE_URL
    assert any(link.url == EBIRD_SITE_URL for link in layer.metadata().links())
    assert any("eBird" in right for right in layer.metadata().rights())
    assert len(layer.actions().actions()) == 1

    features = list(layer.getFeatures())
    assert len(features) == 2

    first = features[0]
    assert first["loc_id"] == "L109516"
    assert first["name"] == "Sapsucker Woods"
    assert first["species_count"] == 245
    assert first["latest_obs"] == "2026-04-10 08:15"
    assert first["ebird_url"] == "https://ebird.org/hotspot/L109516"
    point = first.geometry().asPoint()
    assert point.x() == -76.4508
    assert point.y() == 42.4797

    second = features[1]
    assert second["loc_id"] == "L999999"
    assert second["ebird_url"] == "https://ebird.org/hotspot/L999999"


def test_replace_hotspots_layer_replaces_existing_without_removing_other_layers() -> None:
    project = QgsProject()
    other_layer = QgsVectorLayer("Point?crs=EPSG:4326", "Other Layer", "memory")
    project.addMapLayer(other_layer)

    first = build_hotspots_layer([EbirdHotspot(locId="L1", locName="One", lat=42.4, lng=-76.5)])
    first.setName("Renamed Hotspots")
    replace_hotspots_layer(first, project=project)

    second = build_hotspots_layer([EbirdHotspot(locId="L2", locName="Two", lat=42.5, lng=-76.4)])
    replace_hotspots_layer(second, project=project)

    layers = list(project.mapLayers().values())
    assert len(layers) == 2
    assert other_layer in layers
    assert second in layers
    assert first not in layers


def test_load_hotspots_for_map_view_filters_to_extent() -> None:
    project = QgsProject()
    inside = EbirdHotspot(locId="L1", locName="Inside", lat=42.45, lng=-76.50)
    outside = EbirdHotspot(locId="L2", locName="Outside", lat=42.90, lng=-76.50)
    client: Any = FakeClient([inside, outside])
    iface = FakeMapIface(
        QgsRectangle(-76.6, 42.4, -76.4, 42.5),
        QgsCoordinateReferenceSystem("EPSG:4326"),
    )

    layer = load_hotspots_for_map_view(iface, client, project=project)

    assert len(client.calls) == 1
    features = list(layer.getFeatures())
    assert [f["loc_id"] for f in features] == ["L1"]


def test_load_hotspots_for_polygon_layer_filters_to_polygon_and_uses_selection() -> None:
    project = QgsProject()
    # Triangle in the lower-left of the [0, 0.2] x [0, 0.2] box.
    poly_a = [(0.0, 0.0), (0.2, 0.0), (0.0, 0.2), (0.0, 0.0)]
    poly_b = [(0.3, 0.3), (0.4, 0.3), (0.4, 0.4), (0.3, 0.4), (0.3, 0.3)]
    polygon_layer = _make_polygon_layer([poly_a, poly_b])

    in_a = EbirdHotspot(locId="LA", locName="In A", lat=0.05, lng=0.05)
    in_a_bbox_only = EbirdHotspot(locId="LOUT", locName="Outside Triangle", lat=0.18, lng=0.18)
    in_b = EbirdHotspot(locId="LB", locName="In B", lat=0.35, lng=0.35)
    client: Any = FakeClient([in_a, in_a_bbox_only, in_b])

    # All features: both LA and LB kept, LOUT excluded.
    layer_all = load_hotspots_for_polygon_layer(polygon_layer, client, project=project)
    assert [f["loc_id"] for f in layer_all.getFeatures()] == ["LA", "LB"]

    # Select only the first polygon: only LA kept, and previous hotspots layer replaced.
    first_fid = next(polygon_layer.getFeatures()).id()
    polygon_layer.selectByIds([first_fid])
    layer_selected = load_hotspots_for_polygon_layer(polygon_layer, client, project=project)
    assert [f["loc_id"] for f in layer_selected.getFeatures()] == ["LA"]
    assert len(project.mapLayers()) == 1


def test_load_hotspots_dialog_defaults_and_polygon_selection() -> None:
    project = QgsProject()
    dialog_empty = LoadHotspotsDialog(project=project)
    assert dialog_empty.selected_polygon_layer() is None
    assert not dialog_empty._polygon_radio.isEnabled()

    poly_layer = _make_polygon_layer(
        [[(0.0, 0.0), (0.1, 0.0), (0.1, 0.1), (0.0, 0.1), (0.0, 0.0)]],
        name="My Count Area",
    )
    project.addMapLayer(poly_layer)

    dialog = LoadHotspotsDialog(project=project)
    assert dialog.selected_polygon_layer() is None
    assert dialog._polygon_radio.isEnabled()

    dialog._polygon_radio.setChecked(True)
    assert dialog.selected_polygon_layer() is poly_layer
