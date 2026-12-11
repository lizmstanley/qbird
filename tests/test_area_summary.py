from __future__ import annotations

from datetime import date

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

from qbird.area_summary import (
    COUNT_AREA_FIELD,
    summarize_layers_by_area,
    tag_point_layer_with_areas,
)
from qbird.area_summary_dialog import CountAreaSummaryDialog
from qbird.core.area_summary import (
    HotspotSummaryItem,
    ObservationSummaryItem,
    build_area_summaries,
    count_week_range,
    format_hotspots_cell,
    format_species_cell,
    is_in_count_week,
    is_in_recent_window,
    parse_obs_date,
    rank_hotspots,
)
from qbird.core.birding_schema.ebird_hotspot_schema import EbirdHotspot
from qbird.core.birding_schema.ebird_observation_schema import EbirdObservation
from qbird.core.ebird import EBIRD_SITE_URL
from qbird.hotspots import build_hotspots_layer
from qbird.sightings import build_sightings_layer


def _make_rect_geom(min_x: float, min_y: float, max_x: float, max_y: float) -> QgsGeometry:
    ring = [
        QgsPointXY(min_x, min_y),
        QgsPointXY(max_x, min_y),
        QgsPointXY(max_x, max_y),
        QgsPointXY(min_x, max_y),
        QgsPointXY(min_x, min_y),
    ]
    return QgsGeometry.fromPolygonXY([ring])


def _make_areas_layer(
    areas: list[tuple[str, tuple[float, float, float, float]]],
    *,
    crs_authid: str = "EPSG:4326",
    layer_name: str = "Count Areas",
) -> QgsVectorLayer:
    layer = QgsVectorLayer(f"Polygon?crs={crs_authid}", layer_name, "memory")
    provider = layer.dataProvider()
    provider.addAttributes([QgsField("Name", QMetaType.Type.QString)])
    layer.updateFields()

    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    target_crs = QgsCoordinateReferenceSystem(crs_authid)
    transform = (
        QgsCoordinateTransform(wgs84, target_crs, QgsProject.instance())
        if crs_authid != "EPSG:4326"
        else None
    )

    features: list[QgsFeature] = []
    for name, (min_x, min_y, max_x, max_y) in areas:
        geom = _make_rect_geom(min_x, min_y, max_x, max_y)
        if transform is not None:
            geom.transform(transform)
        feat = QgsFeature(layer.fields())
        feat.setGeometry(geom)
        feat.setAttributes([name])
        features.append(feat)
    provider.addFeatures(features)
    layer.updateExtents()
    return layer


def _sample_obs(
    species: str,
    obs_dt: str,
    lat: float,
    lng: float,
    *,
    sub_id: str = "S1",
) -> EbirdObservation:
    return EbirdObservation(
        speciesCode=species.lower().replace(" ", "")[:6],
        comName=species,
        sciName=f"{species} sci",
        locId="L1",
        locName="Test Loc",
        obsDt=obs_dt,
        lat=lat,
        lng=lng,
        subId=sub_id,
        howMany=1,
        obsValid=True,
    )


def test_parse_obs_date_and_count_week_window() -> None:
    assert parse_obs_date("2025-12-14 08:30") == date(2025, 12, 14)
    assert parse_obs_date("2025-12-14") == date(2025, 12, 14)
    assert parse_obs_date("2025-12-14T08:30:00Z") == date(2025, 12, 14)
    assert parse_obs_date("") is None
    assert parse_obs_date("not-a-date") is None

    count_day = date(2025, 12, 14)
    assert count_week_range(count_day) == (date(2025, 12, 11), date(2025, 12, 17))
    assert is_in_count_week("2025-12-11 07:00", count_day)
    assert is_in_count_week("2025-12-14", count_day)
    assert is_in_count_week("2025-12-17 18:00", count_day)
    assert not is_in_count_week("2025-12-10 23:59", count_day)
    assert not is_in_count_week("2025-12-18 00:01", count_day)


def test_is_in_recent_window() -> None:
    ref = date(2025, 12, 15)
    assert is_in_recent_window("2025-12-15 09:00", ref)
    assert is_in_recent_window("2025-12-08 09:00", ref)
    assert not is_in_recent_window("2025-12-07 23:59", ref)
    assert not is_in_recent_window("2025-12-16 00:01", ref)


def test_rank_hotspots_sorts_by_species_count_desc_then_name() -> None:
    ranked = rank_hotspots(
        [
            HotspotSummaryItem("L1", "Zebra Marsh", 120, "Area A"),
            HotspotSummaryItem("L2", "Alpha Pond", 120, "Area A"),
            HotspotSummaryItem("L3", "Unknown Park", None, "Area A"),
            HotspotSummaryItem("L4", "Big Lake", 250, "Area A"),
        ]
    )
    assert [h.name for h in ranked] == [
        "Big Lake",
        "Alpha Pond",
        "Zebra Marsh",
        "Unknown Park",
    ]
    assert format_hotspots_cell(ranked) == (
        "Big Lake (250), Alpha Pond (120), Zebra Marsh (120), Unknown Park"
    )
    assert format_hotspots_cell([]) == "—"
    assert format_species_cell([]) == "—"


def test_build_area_summaries_aggregates_all_buckets() -> None:
    summaries = build_area_summaries(
        ["Area A", "Area B"],
        hotspots=[
            HotspotSummaryItem("L1", "Small Park", 50, "Area A"),
            HotspotSummaryItem("L2", "Grand Marsh", 210, "Area A"),
            HotspotSummaryItem("L3", "Outside", 300, None),
        ],
        recent_observations=[
            ObservationSummaryItem("Snowy Owl", "2025-12-13 08:00", "Area A"),
            ObservationSummaryItem("American Robin", "2025-12-14 09:00", "Area A"),
            ObservationSummaryItem("American Robin", "2025-12-15 10:00", "Area A"),
            ObservationSummaryItem("Old Finch", "2025-12-01 08:00", "Area A"),
        ],
        notable_observations=[
            ObservationSummaryItem("Snowy Owl", "2025-12-13 08:00", "Area A"),
            ObservationSummaryItem("Gyrfalcon", "2025-12-16 11:00", "Area B"),
        ],
        count_date=date(2025, 12, 14),
        reference_date=date(2025, 12, 15),
    )

    assert len(summaries) == 2
    area_a, area_b = summaries
    assert [h.name for h in area_a.hotspots] == ["Grand Marsh", "Small Park"]
    assert area_a.recent_species == ("American Robin", "Snowy Owl")
    assert area_a.notable_species == ("Snowy Owl",)
    assert area_a.count_week_species == ("American Robin", "Snowy Owl")

    assert area_b.hotspots == ()
    assert area_b.recent_species == ()
    assert area_b.notable_species == ("Gyrfalcon",)
    assert area_b.count_week_species == ("Gyrfalcon",)


def _sample_hotspot(
    loc_id: str,
    name: str,
    lat: float,
    lng: float,
    species_count: int | None,
) -> EbirdHotspot:
    return EbirdHotspot(
        locId=loc_id,
        locName=name,
        lat=lat,
        lng=lng,
        numSpeciesAllTime=species_count,
        latestObsDt="2025-12-14",
    )


def test_tag_point_layer_with_areas_handles_crs_and_outside_points() -> None:
    areas_layer = _make_areas_layer(
        [
            ("Area A", (-122.5, 47.5, -122.4, 47.6)),
            ("Area B", (-122.4, 47.5, -122.3, 47.6)),
        ],
        crs_authid="EPSG:3857",
    )
    hotspots_layer = build_hotspots_layer(
        [
            _sample_hotspot("L1", "West Park", 47.55, -122.45, 180),
            _sample_hotspot("L2", "East Pond", 47.55, -122.35, 95),
            _sample_hotspot("L3", "Far Away", 47.90, -122.90, 220),
        ]
    )

    assignments = tag_point_layer_with_areas(hotspots_layer, areas_layer)

    assert COUNT_AREA_FIELD in hotspots_layer.fields().names()
    by_loc = {feat["loc_id"]: feat[COUNT_AREA_FIELD] for feat in hotspots_layer.getFeatures()}
    assert by_loc["L1"] == "Area A"
    assert by_loc["L2"] == "Area B"
    assert not by_loc["L3"]
    assert set(assignments.values()) == {"Area A", "Area B", None}


def test_summarize_layers_by_area_tags_and_builds_summaries() -> None:
    areas_layer = _make_areas_layer(
        [
            ("North", (-122.5, 47.5, -122.4, 47.6)),
            ("South", (-122.5, 47.4, -122.4, 47.5)),
        ]
    )
    hotspots_layer = build_hotspots_layer(
        [
            _sample_hotspot("L1", "Creek", 47.55, -122.45, 80),
            _sample_hotspot("L2", "Marsh", 47.56, -122.44, 190),
        ]
    )
    recent_layer = build_sightings_layer(
        [
            _sample_obs("Bald Eagle", "2025-12-14 08:00", 47.55, -122.45, sub_id="S1"),
            _sample_obs("Song Sparrow", "2025-12-01 08:00", 47.55, -122.45, sub_id="S2"),
        ],
        kind="recent",
    )
    notable_layer = build_sightings_layer(
        [
            _sample_obs("Snowy Owl", "2025-12-15 09:00", 47.45, -122.45, sub_id="S3"),
        ],
        kind="notable",
    )

    summaries = summarize_layers_by_area(
        areas_layer,
        hotspots_layer=hotspots_layer,
        recent_layer=recent_layer,
        notable_layer=notable_layer,
        count_date=date(2025, 12, 14),
        reference_date=date(2025, 12, 15),
    )

    assert [s.area_name for s in summaries] == ["North", "South"]
    assert [h.name for h in summaries[0].hotspots] == ["Marsh", "Creek"]
    assert summaries[0].recent_species == ("Bald Eagle",)
    assert summaries[0].count_week_species == ("Bald Eagle",)
    assert summaries[1].notable_species == ("Snowy Owl",)
    assert summaries[1].count_week_species == ("Snowy Owl",)

    # Verify layers were tagged in-place
    assert COUNT_AREA_FIELD in hotspots_layer.fields().names()
    assert COUNT_AREA_FIELD in recent_layer.fields().names()
    assert COUNT_AREA_FIELD in notable_layer.fields().names()


def test_dialog_populates_table_and_shows_ebird_attribution() -> None:
    project = QgsProject()
    areas_layer = _make_areas_layer([("Area 1", (-122.5, 47.5, -122.4, 47.6))])
    hotspots_layer = build_hotspots_layer([_sample_hotspot("L1", "Harbor", 47.55, -122.45, 150)])
    recent_layer = build_sightings_layer(
        [_sample_obs("Anna's Hummingbird", "2025-12-14 08:00", 47.55, -122.45)],
        kind="recent",
    )
    notable_layer = build_sightings_layer(
        [_sample_obs("Snowy Owl", "2025-12-15 09:00", 47.55, -122.45)],
        kind="notable",
    )
    for layer in (areas_layer, hotspots_layer, recent_layer, notable_layer):
        project.addMapLayer(layer)

    dialog = CountAreaSummaryDialog(project=project, reference_date=date(2025, 12, 15))
    assert EBIRD_SITE_URL in dialog.attribution_label.text()
    assert dialog.attribution_label.openExternalLinks()

    # Without count date: 4 columns
    dialog._on_summarize()
    assert dialog.table.rowCount() == 1
    assert dialog.table.columnCount() == 4
    assert dialog.table.item(0, 0).text() == "Area 1"
    assert dialog.table.item(0, 1).text() == "Harbor (150)"
    assert dialog.table.item(0, 2).text() == "Anna's Hummingbird"
    assert dialog.table.item(0, 3).text() == "Snowy Owl"

    # With count date: 5 columns including Count Week Species
    dialog.set_count_date(date(2025, 12, 14))
    dialog._on_summarize()
    assert dialog.table.columnCount() == 5
    assert dialog.table.item(0, 4).text() == "Anna's Hummingbird, Snowy Owl"


def test_summarize_rejects_empty_areas_layer() -> None:
    empty_areas = _make_areas_layer([])
    with pytest.raises(ValueError, match="no features"):
        summarize_layers_by_area(empty_areas)
