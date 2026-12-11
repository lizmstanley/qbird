from __future__ import annotations

from collections.abc import Iterator

import pytest
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant

from qbird.core.birding_schema.ebird_observation_schema import EbirdObservation
from qbird.core.ebird import EBIRD_SITE_URL
from qbird.core.geo import bbox_center_and_radius_km, haversine_km
from qbird.sightings import (
    EBIRD_ATTRIBUTION_TEXT,
    NOTABLE_LAYER_KIND,
    NOTABLE_LAYER_NAME,
    RECENT_LAYER_KIND,
    RECENT_LAYER_NAME,
    SightingsDialog,
    build_sightings_layer,
    filter_observations_in_geometry,
    load_sightings,
    polygon_geometry_wgs84,
    polygon_layers_in_project,
    query_params_from_extent,
    replace_project_layer,
)


def _sample_observation(
    *,
    species_code: str = "amerob",
    com_name: str = "American Robin",
    sci_name: str = "Turdus migratorius",
    loc_id: str = "L123",
    loc_name: str = "Central Park",
    obs_dt: str = "2026-04-10 08:15",
    lat: float = 40.7812,
    lng: float = -73.9665,
    sub_id: str = "S12345",
    how_many: int | None = 3,
    obs_valid: bool | None = None,
) -> EbirdObservation:
    return EbirdObservation(
        speciesCode=species_code,
        comName=com_name,
        sciName=sci_name,
        locId=loc_id,
        locName=loc_name,
        obsDt=obs_dt,
        lat=lat,
        lng=lng,
        subId=sub_id,
        howMany=how_many,
        obsValid=obs_valid,
    )


def _make_polygon_layer(
    name: str,
    polygons_wkt: list[str],
    crs_authid: str = "EPSG:4326",
) -> QgsVectorLayer:
    layer = QgsVectorLayer(f"Polygon?crs={crs_authid}", name, "memory")
    provider = layer.dataProvider()
    assert provider is not None
    features: list[QgsFeature] = []
    for wkt in polygons_wkt:
        feat = QgsFeature()
        feat.setGeometry(QgsGeometry.fromWkt(wkt))
        features.append(feat)
    provider.addFeatures(features)
    layer.updateExtents()
    return layer


def _is_null(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, QVariant):
        return bool(value.isNull())
    return False


class FakeEbirdClient:
    def __init__(
        self,
        recent: list[EbirdObservation] | None = None,
        notable: list[EbirdObservation] | None = None,
    ) -> None:
        self._recent = recent or []
        self._notable = notable or []
        self.calls: list[tuple[str, float, float, float, int]] = []

    def fetch_recent_observations(
        self,
        lat: float,
        lng: float,
        *,
        dist_km: float = 25.0,
        back_days: int = 7,
    ) -> list[EbirdObservation]:
        self.calls.append(("recent", lat, lng, dist_km, back_days))
        return list(self._recent)

    def fetch_recent_notable_observations(
        self,
        lat: float,
        lng: float,
        *,
        dist_km: float = 25.0,
        back_days: int = 7,
    ) -> list[EbirdObservation]:
        self.calls.append(("notable", lat, lng, dist_km, back_days))
        return list(self._notable)


def test_haversine_km_zero_and_known_distance() -> None:
    assert haversine_km(40.0, -74.0, 40.0, -74.0) == pytest.approx(0.0, abs=1e-9)
    # 1 degree of latitude is ~111.195 km.
    assert haversine_km(0.0, 0.0, 1.0, 0.0) == pytest.approx(111.195, rel=1e-3)


def test_bbox_center_and_radius_km() -> None:
    lat, lng, radius_km = bbox_center_and_radius_km(40.0, -74.0, 40.2, -73.8)
    assert lat == pytest.approx(40.1)
    assert lng == pytest.approx(-73.9)
    assert 13.0 < radius_km < 15.0


def test_build_sightings_layer_populates_fields_null_count_and_attribution() -> None:
    observations = [
        _sample_observation(
            com_name="Snowy Owl",
            how_many=None,
            obs_valid=True,
            lat=42.36,
            lng=-71.06,
        ),
        _sample_observation(
            species_code="baleag",
            com_name="Bald Eagle",
            how_many=2,
            obs_valid=False,
            lat=42.37,
            lng=-71.07,
        ),
    ]

    layer = build_sightings_layer(observations, kind="notable")

    assert layer.name() == NOTABLE_LAYER_NAME
    assert layer.providerType() == "memory"
    assert layer.crs().authid() == "EPSG:4326"
    assert layer.featureCount() == 2
    assert layer.serverProperties().attribution() == EBIRD_ATTRIBUTION_TEXT
    assert layer.serverProperties().attributionUrl() == EBIRD_SITE_URL
    assert any(EBIRD_SITE_URL in right for right in layer.metadata().rights())
    assert any(link.url == EBIRD_SITE_URL for link in layer.metadata().links())

    features = list(layer.getFeatures())
    first = features[0]
    assert first["species"] == "Snowy Owl"
    assert _is_null(first["count"])
    assert first["obs_date"] == "2026-04-10 08:15"
    assert first["location"] == "Central Park"
    assert first["confirmed"] is True
    point = first.geometry().asPoint()
    assert point.x() == pytest.approx(-71.06)
    assert point.y() == pytest.approx(42.36)

    second = features[1]
    assert second["species"] == "Bald Eagle"
    assert second["count"] == 2
    assert second["confirmed"] is False


@pytest.fixture
def project() -> Iterator[QgsProject]:
    proj = QgsProject.instance()
    assert proj is not None
    proj.clear()
    yield proj
    proj.clear()


def test_replace_project_layer_replaces_same_kind_only(project: QgsProject) -> None:
    recent_1 = build_sightings_layer([_sample_observation()], kind="recent")
    notable_1 = build_sightings_layer([_sample_observation()], kind="notable")
    replace_project_layer(project, recent_1, layer_kind=RECENT_LAYER_KIND)
    replace_project_layer(project, notable_1, layer_kind=NOTABLE_LAYER_KIND)

    recent_2 = build_sightings_layer(
        [_sample_observation(com_name="Blue Jay"), _sample_observation(com_name="House Finch")],
        kind="recent",
    )
    replace_project_layer(project, recent_2, layer_kind=RECENT_LAYER_KIND)

    layers = list(project.mapLayers().values())
    assert len(layers) == 2
    names = {layer.name(): layer for layer in layers}
    assert set(names) == {RECENT_LAYER_NAME, NOTABLE_LAYER_NAME}
    assert names[RECENT_LAYER_NAME].featureCount() == 2
    assert names[NOTABLE_LAYER_NAME].featureCount() == 1
    project.clear()


def test_query_params_from_extent_transforms_projected_crs(project: QgsProject) -> None:
    # Web Mercator box around (0, 0)
    extent = QgsRectangle(-10000.0, -10000.0, 10000.0, 10000.0)
    lat, lng, dist_km = query_params_from_extent(
        extent,
        QgsCoordinateReferenceSystem("EPSG:3857"),
        transform_context=project.transformContext(),
    )
    assert lat == pytest.approx(0.0, abs=1e-4)
    assert lng == pytest.approx(0.0, abs=1e-4)
    assert 13.0 < dist_km < 15.0


def test_query_params_from_empty_extent_raises(project: QgsProject) -> None:
    with pytest.raises(ValueError, match="empty extent"):
        query_params_from_extent(
            QgsRectangle(),
            QgsCoordinateReferenceSystem("EPSG:4326"),
            transform_context=project.transformContext(),
        )


def test_polygon_filter_and_selected_features(project: QgsProject) -> None:
    poly_layer = _make_polygon_layer(
        "Count Areas",
        [
            "POLYGON((-74.0 40.7, -73.9 40.7, -73.9 40.8, -74.0 40.8, -74.0 40.7))",
            "POLYGON((-73.8 40.7, -73.7 40.7, -73.7 40.8, -73.8 40.8, -73.8 40.7))",
        ],
    )
    inside_first = _sample_observation(com_name="Inside First", lat=40.75, lng=-73.95)
    inside_second = _sample_observation(com_name="Inside Second", lat=40.75, lng=-73.75)
    outside = _sample_observation(com_name="Outside", lat=40.95, lng=-73.95)

    all_geom = polygon_geometry_wgs84(poly_layer, transform_context=project.transformContext())
    kept_all = filter_observations_in_geometry([inside_first, inside_second, outside], all_geom)
    assert [obs.comName for obs in kept_all] == ["Inside First", "Inside Second"]

    first_id = next(poly_layer.getFeatures()).id()
    poly_layer.selectByIds([first_id])
    selected_geom = polygon_geometry_wgs84(poly_layer, transform_context=project.transformContext())
    kept_selected = filter_observations_in_geometry(
        [inside_first, inside_second, outside],
        selected_geom,
    )
    assert [obs.comName for obs in kept_selected] == ["Inside First"]


def test_load_sightings_for_extent_and_polygon(project: QgsProject) -> None:
    inside = _sample_observation(com_name="Inside Bird", lat=40.75, lng=-73.95, obs_valid=True)
    outside = _sample_observation(com_name="Outside Bird", lat=40.95, lng=-73.95, obs_valid=False)
    client = FakeEbirdClient(recent=[inside, outside], notable=[inside, outside])

    recent_layer = load_sightings(
        kind="recent",
        back_days=14,
        client=client,  # type: ignore[arg-type]
        project=project,
        extent=QgsRectangle(-74.0, 40.7, -73.9, 40.8),
        extent_crs=QgsCoordinateReferenceSystem("EPSG:4326"),
    )
    assert recent_layer.name() == RECENT_LAYER_NAME
    assert recent_layer.featureCount() == 2
    assert client.calls[0][0] == "recent"
    assert client.calls[0][4] == 14

    poly_layer = _make_polygon_layer(
        "Area A",
        ["POLYGON((-74.0 40.7, -73.9 40.7, -73.9 40.8, -74.0 40.8, -74.0 40.7))"],
    )
    notable_layer = load_sightings(
        kind="notable",
        back_days=30,
        client=client,  # type: ignore[arg-type]
        project=project,
        polygon_layer=poly_layer,
    )
    assert notable_layer.name() == NOTABLE_LAYER_NAME
    assert notable_layer.featureCount() == 1
    assert next(notable_layer.getFeatures())["species"] == "Inside Bird"
    assert client.calls[1][0] == "notable"
    assert client.calls[1][4] == 30
    project.clear()


def test_sightings_dialog_defaults_and_polygon_selection(project: QgsProject) -> None:
    dialog_no_poly = SightingsDialog(kind="recent", polygon_layers=[])
    assert dialog_no_poly.back_days == 7
    assert not dialog_no_poly.use_polygon
    assert dialog_no_poly.selected_polygon_layer is None

    poly_layer = _make_polygon_layer(
        "My Area",
        ["POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))"],
    )
    point_layer = build_sightings_layer([], kind="recent")
    project.addMapLayer(poly_layer)
    project.addMapLayer(point_layer)

    found_polygons = polygon_layers_in_project(project)
    assert found_polygons == [poly_layer]

    dialog_with_poly = SightingsDialog(kind="notable", polygon_layers=found_polygons)
    dialog_with_poly._days_spin.setValue(21)
    dialog_with_poly._polygon_radio.setChecked(True)
    assert dialog_with_poly.back_days == 21
    assert dialog_with_poly.use_polygon
    assert dialog_with_poly.selected_polygon_layer is poly_layer
    project.clear()


def test_bbox_center_and_radius_clamps_out_of_range_coords() -> None:
    lat, lng, radius_km = bbox_center_and_radius_km(-100.0, 170.0, 100.0, 210.0)
    assert -90.0 <= lat <= 90.0
    assert -180.0 <= lng <= 180.0
    assert radius_km > 0.0


def test_build_sightings_layer_null_confirmed_for_recent() -> None:
    layer = build_sightings_layer([_sample_observation(obs_valid=None)], kind="recent")
    feat = next(layer.getFeatures())
    assert _is_null(feat["confirmed"])


def test_polygon_geometry_wgs84_projected_and_empty_layer(project: QgsProject) -> None:
    projected = _make_polygon_layer(
        "Projected Area",
        ["POLYGON((-10000 -10000, 10000 -10000, 10000 10000, -10000 10000, -10000 -10000))"],
        crs_authid="EPSG:3857",
    )
    geom = polygon_geometry_wgs84(projected, transform_context=project.transformContext())
    bbox = geom.boundingBox()
    assert -1.0 < bbox.xMinimum() < 0.0 < bbox.xMaximum() < 1.0
    assert -1.0 < bbox.yMinimum() < 0.0 < bbox.yMaximum() < 1.0

    empty_layer = _make_polygon_layer("Empty", [])
    with pytest.raises(ValueError, match="contains no geometry"):
        polygon_geometry_wgs84(empty_layer, transform_context=project.transformContext())


class _FakeMapSettings:
    def __init__(self, crs: QgsCoordinateReferenceSystem) -> None:
        self._crs = crs

    def destinationCrs(self) -> QgsCoordinateReferenceSystem:
        return self._crs


class _FakeCanvas:
    def __init__(self, extent: QgsRectangle, crs: QgsCoordinateReferenceSystem) -> None:
        self._extent = extent
        self._settings = _FakeMapSettings(crs)

    def extent(self) -> QgsRectangle:
        return self._extent

    def mapSettings(self) -> _FakeMapSettings:
        return self._settings


class _FakeIfaceWithCanvas:
    def __init__(self, extent: QgsRectangle, crs_authid: str = "EPSG:4326") -> None:
        self._canvas = _FakeCanvas(extent, QgsCoordinateReferenceSystem(crs_authid))

    def mainWindow(self) -> None:
        return None

    def mapCanvas(self) -> _FakeCanvas:
        return self._canvas


class _FakeKeyStore:
    def __init__(self, key: str | None = None, error: Exception | None = None) -> None:
        self._key = key
        self._error = error

    def get_key(self) -> str | None:
        if self._error is not None:
            raise self._error
        return self._key


def test_run_sightings_action_paths(
    monkeypatch: pytest.MonkeyPatch,
    project: QgsProject,
) -> None:
    from qgis.PyQt.QtWidgets import QDialog

    from qbird.auth import EbirdAuthStorageError
    from qbird.core.ebird import EbirdUnreachableError
    from qbird.sightings import run_sightings_action

    warnings: list[str] = []
    monkeypatch.setattr(
        "qbird.sightings._show_warning",
        lambda _parent, _title, msg: warnings.append(msg),
    )

    iface = _FakeIfaceWithCanvas(QgsRectangle(-74.0, 40.7, -73.9, 40.8))

    # Missing API key
    assert (
        run_sightings_action(
            iface,
            kind="recent",
            key_store=_FakeKeyStore(key=None),  # type: ignore[arg-type]
            project=project,
        )
        is None
    )
    assert "No eBird API key" in warnings[-1]

    # Auth storage error
    assert (
        run_sightings_action(
            iface,
            kind="recent",
            key_store=_FakeKeyStore(error=EbirdAuthStorageError("auth locked")),  # type: ignore[arg-type]
            project=project,
        )
        is None
    )
    assert warnings[-1] == "auth locked"

    # Cancelled dialog
    monkeypatch.setattr(SightingsDialog, "exec_", lambda _self: int(QDialog.Rejected))
    assert (
        run_sightings_action(
            iface,
            kind="recent",
            key_store=_FakeKeyStore(key="test-key"),  # type: ignore[arg-type]
            project=project,
        )
        is None
    )

    # Accepted dialog (map view)
    monkeypatch.setattr(SightingsDialog, "exec_", lambda _self: int(QDialog.Accepted))
    fake_client = FakeEbirdClient(recent=[_sample_observation()])
    layer = run_sightings_action(
        iface,
        kind="recent",
        key_store=_FakeKeyStore(key="test-key"),  # type: ignore[arg-type]
        client_factory=lambda _key: fake_client,  # type: ignore[arg-type, return-value]
        project=project,
    )
    assert layer is not None
    assert layer.featureCount() == 1

    # EbirdError surfaces as warning
    class _FailingClient:
        def fetch_recent_observations(self, *_args: object, **_kwargs: object) -> list[object]:
            raise EbirdUnreachableError("network down")

    assert (
        run_sightings_action(
            iface,
            kind="recent",
            key_store=_FakeKeyStore(key="test-key"),  # type: ignore[arg-type]
            client_factory=lambda _key: _FailingClient(),  # type: ignore[arg-type, return-value]
            project=project,
        )
        is None
    )
    assert warnings[-1] == "network down"
    project.clear()
