from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from qgis.core import (
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemMap,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsMapLayer,
    QgsPrintLayout,
    QgsProject,
    QgsRasterLayer,
    QgsTextFormat,
    QgsUnitTypes,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QFont

from qbird.area_coverage import _feature_area_name
from qbird.area_summary import _validate_polygon_layer, summarize_layers_by_area
from qbird.core.map_export import (
    ATLAS_LAYOUT_NAME,
    EBIRD_MAP_ATTRIBUTION,
    build_feature_id_case_expression,
    format_target_species_panel,
)


@dataclass(frozen=True)
class ExportResult:
    output_path: Path
    page_count: int
    layout_name: str


def _make_text_format(point_size: float, *, bold: bool = False) -> QgsTextFormat:
    fmt = QgsTextFormat()
    font = QFont()
    font.setBold(bold)
    fmt.setFont(font)
    fmt.setSize(point_size)
    return fmt


def list_raster_layers(project: QgsProject) -> list[QgsRasterLayer]:
    layers: list[QgsRasterLayer] = []
    for layer in project.mapLayers().values():
        if isinstance(layer, QgsRasterLayer) and layer.isValid():
            layers.append(layer)
    return layers


def build_area_map_layout(
    areas_layer: QgsVectorLayer,
    *,
    circle_layer: QgsVectorLayer | None = None,
    basemap_layer: QgsMapLayer | None = None,
    hotspots_layer: QgsVectorLayer | None = None,
    recent_layer: QgsVectorLayer | None = None,
    notable_layer: QgsVectorLayer | None = None,
    count_date: date | None = None,
    reference_date: date | None = None,
    project: QgsProject | None = None,
    layout_name: str = ATLAS_LAYOUT_NAME,
    tag_layers: bool = True,
) -> QgsPrintLayout:
    """Build and register a QGIS print layout atlas with one page per count area."""
    _validate_polygon_layer(areas_layer, "Count areas")
    if circle_layer is not None:
        _validate_polygon_layer(circle_layer, "Count circle")

    target_project = project if project is not None else QgsProject.instance()

    summaries = summarize_layers_by_area(
        areas_layer,
        hotspots_layer=hotspots_layer,
        recent_layer=recent_layer,
        notable_layer=notable_layer,
        count_date=count_date,
        reference_date=reference_date,
        project=target_project,
        tag_layers=tag_layers,
    )
    summary_by_name = {s.area_name: s for s in summaries}

    area_name_by_fid: dict[int, str] = {}
    panel_text_by_fid: dict[int, str] = {}
    for feat in areas_layer.getFeatures():
        area_name = _feature_area_name(feat)
        area_name_by_fid[feat.id()] = area_name
        summary = summary_by_name.get(area_name)
        panel_text_by_fid[feat.id()] = (
            format_target_species_panel(summary)
            if summary is not None
            else "No target species or hotspots recorded."
        )

    if not area_name_by_fid:
        raise ValueError("Count areas layer has no features.")

    manager = target_project.layoutManager()
    existing = manager.layoutByName(layout_name)
    if existing is not None:
        manager.removeLayout(existing)

    layout = QgsPrintLayout(target_project)
    layout.initializeDefaults()
    layout.setName(layout_name)

    area_name_expr = build_feature_id_case_expression(area_name_by_fid, default="Count Area")
    panel_expr = build_feature_id_case_expression(
        panel_text_by_fid,
        default="No target species or hotspots recorded.",
    )

    atlas = layout.atlas()
    atlas.setEnabled(True)
    atlas.setCoverageLayer(areas_layer)
    atlas.setHideCoverage(False)
    atlas.setPageNameExpression(area_name_expr)

    mm = QgsUnitTypes.LayoutMillimeters

    title_label = QgsLayoutItemLabel(layout)
    title_label.setId("area_title")
    title_label.setText(f"[% {area_name_expr} %]")
    title_label.setTextFormat(_make_text_format(16, bold=True))
    title_label.attemptMove(QgsLayoutPoint(10, 8, mm))
    title_label.attemptResize(QgsLayoutSize(277, 13, mm))
    layout.addLayoutItem(title_label)

    map_item = QgsLayoutItemMap(layout)
    map_item.setId("area_map")
    map_item.attemptMove(QgsLayoutPoint(10, 23, mm))
    map_item.attemptResize(QgsLayoutSize(195, 171, mm))
    map_item.setFrameEnabled(True)
    map_item.setExtent(areas_layer.extent())
    map_layers: list[QgsMapLayer] = []
    for layer in (hotspots_layer, areas_layer, circle_layer, basemap_layer):
        if layer is not None and layer.isValid() and layer not in map_layers:
            map_layers.append(layer)
    map_item.setLayers(map_layers)
    map_item.setKeepLayerSet(True)
    map_item.setAtlasDriven(True)
    map_item.setAtlasScalingMode(QgsLayoutItemMap.Auto)
    map_item.setAtlasMargin(0.10)
    layout.addLayoutItem(map_item)

    species_label = QgsLayoutItemLabel(layout)
    species_label.setId("target_species")
    species_label.setText(f"[% {panel_expr} %]")
    species_label.setTextFormat(_make_text_format(9))
    species_label.setFrameEnabled(True)
    species_label.setMarginX(3)
    species_label.setMarginY(3)
    species_label.attemptMove(QgsLayoutPoint(210, 23, mm))
    species_label.attemptResize(QgsLayoutSize(77, 171, mm))
    layout.addLayoutItem(species_label)

    footer_label = QgsLayoutItemLabel(layout)
    footer_label.setId("ebird_attribution")
    footer_label.setText(EBIRD_MAP_ATTRIBUTION)
    footer_label.setTextFormat(_make_text_format(8))
    footer_label.attemptMove(QgsLayoutPoint(10, 197, mm))
    footer_label.attemptResize(QgsLayoutSize(277, 8, mm))
    layout.addLayoutItem(footer_label)

    manager.addLayout(layout)
    return layout


def export_area_maps_pdf(
    output_path: str | Path,
    areas_layer: QgsVectorLayer,
    *,
    circle_layer: QgsVectorLayer | None = None,
    basemap_layer: QgsMapLayer | None = None,
    hotspots_layer: QgsVectorLayer | None = None,
    recent_layer: QgsVectorLayer | None = None,
    notable_layer: QgsVectorLayer | None = None,
    count_date: date | None = None,
    reference_date: date | None = None,
    project: QgsProject | None = None,
    layout_name: str = ATLAS_LAYOUT_NAME,
    tag_layers: bool = True,
) -> ExportResult:
    """Build a count-area atlas layout and export it as a multi-page PDF."""
    cleaned_path = str(output_path).strip()
    if not cleaned_path:
        raise ValueError("Output PDF path must not be empty.")
    out_path = Path(cleaned_path)

    layout = build_area_map_layout(
        areas_layer,
        circle_layer=circle_layer,
        basemap_layer=basemap_layer,
        hotspots_layer=hotspots_layer,
        recent_layer=recent_layer,
        notable_layer=notable_layer,
        count_date=count_date,
        reference_date=reference_date,
        project=project,
        layout_name=layout_name,
        tag_layers=tag_layers,
    )

    atlas = layout.atlas()
    atlas.updateFeatures()
    page_count = atlas.count()
    if page_count <= 0:
        raise ValueError("Count areas layer produced no atlas pages.")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    settings = QgsLayoutExporter.PdfExportSettings()
    result, error_message = QgsLayoutExporter.exportToPdf(atlas, str(out_path), settings)
    if result != QgsLayoutExporter.Success:
        detail = error_message or f"export error code {int(result)}"
        raise RuntimeError(f"Failed to export area maps PDF: {detail}")

    return ExportResult(
        output_path=out_path,
        page_count=page_count,
        layout_name=layout.name(),
    )
