from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from qgis.core import (
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsLayoutItemLabel,
    QgsLayoutItemMap,
    QgsLayoutItemPicture,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QMetaType

from qbird.core.area_summary import AreaSummary, HotspotSummaryItem
from qbird.core.map_export import (
    ATLAS_LAYOUT_NAME,
    EBIRD_MAP_ATTRIBUTION,
    MAX_PANEL_HOTSPOTS,
    build_feature_id_case_expression,
    escape_qgis_string_literal,
    format_target_species_panel,
)
from qbird.hotspots import HOTSPOTS_LAYER_KIND, LAYER_KIND_PROPERTY
from qbird.map_export import build_area_map_layout, export_area_maps_pdf
from qbird.map_export_dialog import ExportAreaMapsDialog
from qbird.sightings import NOTABLE_LAYER_KIND, RECENT_LAYER_KIND


def _make_areas_layer(
    name: str = "Count Areas",
    *,
    areas: list[tuple[str, list[tuple[float, float]]]] | None = None,
) -> QgsVectorLayer:
    layer = QgsVectorLayer("Polygon?crs=EPSG:4326", name, "memory")
    provider = layer.dataProvider()
    provider.addAttributes([QgsField("name", QMetaType.Type.QString)])
    layer.updateFields()

    if areas is None:
        areas = [
            (
                "North Marsh",
                [(-122.4, 37.8), (-122.3, 37.8), (-122.3, 37.9), (-122.4, 37.9), (-122.4, 37.8)],
            ),
            (
                "South O'Brien",
                [(-122.4, 37.7), (-122.3, 37.7), (-122.3, 37.8), (-122.4, 37.8), (-122.4, 37.7)],
            ),
        ]

    features: list[QgsFeature] = []
    for area_name, coords in areas:
        feat = QgsFeature(layer.fields())
        feat.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in coords]]))
        feat.setAttributes([area_name])
        features.append(feat)
    if features:
        provider.addFeatures(features)
    layer.updateExtents()
    return layer


def _make_hotspots_layer() -> QgsVectorLayer:
    layer = QgsVectorLayer("Point?crs=EPSG:4326", "eBird Hotspots", "memory")
    layer.setCustomProperty(LAYER_KIND_PROPERTY, HOTSPOTS_LAYER_KIND)
    provider = layer.dataProvider()
    provider.addAttributes(
        [
            QgsField("loc_id", QMetaType.Type.QString),
            QgsField("name", QMetaType.Type.QString),
            QgsField("species_count", QMetaType.Type.Int),
        ]
    )
    layer.updateFields()
    feat = QgsFeature(layer.fields())
    feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(-122.35, 37.85)))
    feat.setAttributes(["L1", "Marsh Overlook", 142])
    provider.addFeatures([feat])
    layer.updateExtents()
    return layer


def _make_sightings_layer(name: str, kind: str, species: str, obs_date: str) -> QgsVectorLayer:
    layer = QgsVectorLayer("Point?crs=EPSG:4326", name, "memory")
    layer.setCustomProperty(LAYER_KIND_PROPERTY, kind)
    provider = layer.dataProvider()
    provider.addAttributes(
        [
            QgsField("species", QMetaType.Type.QString),
            QgsField("obs_date", QMetaType.Type.QString),
        ]
    )
    layer.updateFields()
    feat = QgsFeature(layer.fields())
    feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(-122.35, 37.85)))
    feat.setAttributes([species, obs_date])
    provider.addFeatures([feat])
    layer.updateExtents()
    return layer


def test_format_target_species_panel_includes_all_sections_and_caps_hotspots() -> None:
    hotspots = tuple(
        HotspotSummaryItem(
            loc_id=f"L{i}",
            name=f"Spot {i}",
            species_count=100 - i if i < 9 else None,
            count_area="North",
        )
        for i in range(MAX_PANEL_HOTSPOTS + 2)
    )
    summary = AreaSummary(
        area_name="North",
        hotspots=hotspots,
        recent_species=("American Robin", "Song Sparrow"),
        notable_species=("Snowy Owl",),
        count_week_species=("Northern Saw-whet Owl",),
    )

    text = format_target_species_panel(summary)

    assert "Notable sightings:\nSnowy Owl" in text
    assert "Recent (last 7 days):\nAmerican Robin, Song Sparrow" in text
    assert "Count week:\nNorthern Saw-whet Owl" in text
    assert "• Spot 0 (100)" in text
    assert f"• Spot {MAX_PANEL_HOTSPOTS - 1}" in text
    assert f"• Spot {MAX_PANEL_HOTSPOTS}" not in text


def test_format_target_species_panel_empty() -> None:
    summary = AreaSummary(
        area_name="Empty",
        hotspots=(),
        recent_species=(),
        notable_species=(),
        count_week_species=None,
    )
    assert format_target_species_panel(summary) == "No target species or hotspots recorded."


def test_qgis_case_expression_escapes_single_quotes() -> None:
    assert escape_qgis_string_literal("O'Brien's") == "'O''Brien''s'"
    expr = build_feature_id_case_expression({1: "North", 2: "South O'Brien"}, default="Area")
    assert (
        expr == "CASE WHEN $id = 1 THEN 'North' WHEN $id = 2 THEN 'South O''Brien' ELSE 'Area' END"
    )
    assert build_feature_id_case_expression({}, default="Fallback") == "'Fallback'"


def test_build_area_map_layout_configures_atlas_items_and_attribution() -> None:
    project = QgsProject()
    areas = _make_areas_layer()
    circle = _make_areas_layer(
        "CBC Count Circle",
        areas=[
            (
                "Circle",
                [(-122.5, 37.6), (-122.2, 37.6), (-122.2, 38.0), (-122.5, 38.0), (-122.5, 37.6)],
            )
        ],
    )
    hotspots = _make_hotspots_layer()
    recent = _make_sightings_layer("Recent", RECENT_LAYER_KIND, "American Robin", "2026-12-14")
    notable = _make_sightings_layer("Notable", NOTABLE_LAYER_KIND, "Snowy Owl", "2026-12-15")
    for layer in (areas, circle, hotspots, recent, notable):
        project.addMapLayer(layer)

    layout = build_area_map_layout(
        areas,
        circle_layer=circle,
        hotspots_layer=hotspots,
        recent_layer=recent,
        notable_layer=notable,
        reference_date=date(2026, 12, 16),
        project=project,
    )

    assert layout.name() == ATLAS_LAYOUT_NAME
    atlas = layout.atlas()
    assert atlas.enabled() is True
    assert atlas.coverageLayer() is areas
    assert atlas.hideCoverage() is False

    items_by_id = {item.id(): item for item in layout.items() if hasattr(item, "id")}
    assert isinstance(items_by_id["area_title"], QgsLayoutItemLabel)
    assert isinstance(items_by_id["area_map"], QgsLayoutItemMap)
    assert isinstance(items_by_id["target_species"], QgsLayoutItemLabel)
    assert isinstance(items_by_id["ebird_attribution"], QgsLayoutItemLabel)

    assert "Data: eBird.org" in items_by_id["ebird_attribution"].text()
    assert items_by_id["ebird_attribution"].text() == EBIRD_MAP_ATTRIBUTION
    assert not any(isinstance(item, QgsLayoutItemPicture) for item in layout.items())

    map_item = items_by_id["area_map"]
    assert map_item.atlasDriven() is True
    assert map_item.layers() == [hotspots, areas, circle]

    # Re-building replaces the layout instead of stacking duplicates.
    build_area_map_layout(areas, project=project, tag_layers=False)
    matching = [
        lyt for lyt in project.layoutManager().printLayouts() if lyt.name() == ATLAS_LAYOUT_NAME
    ]
    assert len(matching) == 1


def test_build_area_map_layout_rejects_empty_areas() -> None:
    empty_areas = _make_areas_layer(areas=[])
    with pytest.raises(ValueError, match="no features"):
        build_area_map_layout(empty_areas, project=QgsProject())


def test_export_area_maps_pdf_creates_multipage_pdf(tmp_path: Path) -> None:
    project = QgsProject()
    areas = _make_areas_layer()
    hotspots = _make_hotspots_layer()
    notable = _make_sightings_layer("Notable", NOTABLE_LAYER_KIND, "Snowy Owl", "2026-12-15")
    for layer in (areas, hotspots, notable):
        project.addMapLayer(layer)

    out_pdf = tmp_path / "nested" / "area-maps.pdf"
    result = export_area_maps_pdf(
        out_pdf,
        areas,
        hotspots_layer=hotspots,
        notable_layer=notable,
        reference_date=date(2026, 12, 16),
        project=project,
    )

    assert result.output_path == out_pdf
    assert result.page_count == 2
    assert out_pdf.exists()
    raw = out_pdf.read_bytes()
    assert raw.startswith(b"%PDF-")
    assert len(raw) > 1000


def test_export_area_maps_pdf_rejects_empty_path() -> None:
    areas = _make_areas_layer()
    with pytest.raises(ValueError, match="Output PDF path"):
        export_area_maps_pdf("   ", areas, project=QgsProject())


def test_export_dialog_auto_selects_layers_and_exports(tmp_path: Path) -> None:
    project = QgsProject()
    areas = _make_areas_layer("Count Areas")
    circle = _make_areas_layer(
        "CBC Count Circle",
        areas=[
            (
                "Circle",
                [(-122.5, 37.6), (-122.2, 37.6), (-122.2, 38.0), (-122.5, 38.0), (-122.5, 37.6)],
            )
        ],
    )
    hotspots = _make_hotspots_layer()
    for layer in (areas, circle, hotspots):
        project.addMapLayer(layer)

    dialog = ExportAreaMapsDialog(project=project, reference_date=date(2026, 12, 16))
    assert "Data: eBird.org" in dialog.attribution_label.text()

    # Empty output path shows validation message.
    dialog._on_export()
    assert "output PDF" in dialog.status_text

    out_pdf = tmp_path / "dialog-export.pdf"
    dialog.set_output_path(str(out_pdf))
    dialog._on_export()

    assert dialog.last_result is not None
    assert dialog.last_result.page_count == 2
    assert out_pdf.exists()
    assert "Exported 2 pages" in dialog.status_text
