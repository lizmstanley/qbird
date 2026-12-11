from __future__ import annotations

from datetime import date

from qgis.core import QgsMapLayer, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QDate
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from qbird.area_summary_dialog import list_point_layers
from qbird.core.ebird import EBIRD_SITE_URL
from qbird.coverage_dialog import list_polygon_layers
from qbird.hotspots import HOTSPOTS_LAYER_KIND, LAYER_KIND_PROPERTY
from qbird.map_export import ExportResult, export_area_maps_pdf, list_raster_layers
from qbird.sightings import NOTABLE_LAYER_KIND, RECENT_LAYER_KIND


class ExportAreaMapsDialog(QDialog):  # type: ignore[misc]
    """Dialog for building a per-area print layout atlas and exporting it to PDF."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        project: QgsProject | None = None,
        reference_date: date | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project if project is not None else QgsProject.instance()
        self._reference_date = reference_date
        self.last_result: ExportResult | None = None

        self.setWindowTitle("Export Area Maps")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)

        intro = QLabel(
            "Build a QGIS print layout atlas with one page per count area (area name, "
            "boundary, circle outline, basemap, hotspots, and target species) and export a PDF."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self._areas_combo = QComboBox()
        self._circle_combo = QComboBox()
        self._basemap_combo = QComboBox()
        self._hotspots_combo = QComboBox()
        self._recent_combo = QComboBox()
        self._notable_combo = QComboBox()

        form.addRow("Count Areas Layer:", self._areas_combo)
        form.addRow("Count Circle Layer:", self._circle_combo)
        form.addRow("Basemap Layer:", self._basemap_combo)
        form.addRow("Hotspots Layer:", self._hotspots_combo)
        form.addRow("Recent Sightings Layer:", self._recent_combo)
        form.addRow("Notable Sightings Layer:", self._notable_combo)

        count_date_row = QHBoxLayout()
        self._count_date_check = QCheckBox("Include count week (count day ± 3 days):")
        self._count_date_edit = QDateEdit()
        self._count_date_edit.setCalendarPopup(True)
        self._count_date_edit.setDisplayFormat("yyyy-MM-dd")
        self._count_date_edit.setDate(QDate.currentDate())
        self._count_date_edit.setEnabled(False)
        self._count_date_check.toggled.connect(self._count_date_edit.setEnabled)
        count_date_row.addWidget(self._count_date_check)
        count_date_row.addWidget(self._count_date_edit)
        count_date_row.addStretch()
        form.addRow("Count Date:", count_date_row)

        output_row = QHBoxLayout()
        self._output_edit = QLineEdit()
        self._output_edit.setPlaceholderText("/path/to/count-area-maps.pdf")
        self._browse_button = QPushButton("Browse...")
        self._browse_button.clicked.connect(self._on_browse)
        output_row.addWidget(self._output_edit)
        output_row.addWidget(self._browse_button)
        form.addRow("Output PDF:", output_row)

        layout.addLayout(form)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        self.attribution_label = QLabel(
            f'Exported maps include "Data: eBird.org" (<a href="{EBIRD_SITE_URL}">eBird.org</a>) '
            "— non-commercial use only; no Cornell Lab or eBird logos."
        )
        self.attribution_label.setOpenExternalLinks(True)
        self.attribution_label.setWordWrap(True)
        layout.addWidget(self.attribution_label)

        self._button_box = QDialogButtonBox(QDialogButtonBox.Close)
        self._export_button = QPushButton("Export PDF")
        self._export_button.clicked.connect(self._on_export)
        self._button_box.addButton(self._export_button, QDialogButtonBox.ActionRole)
        self._button_box.rejected.connect(self.reject)
        layout.addWidget(self._button_box)

        self.refresh_layers()

    @property
    def status_text(self) -> str:
        return str(self._status_label.text())

    def set_output_path(self, path: str) -> None:
        self._output_edit.setText(path)

    def output_path(self) -> str:
        return str(self._output_edit.text()).strip()

    def set_count_date(self, value: date | None) -> None:
        if value is None:
            self._count_date_check.setChecked(False)
        else:
            self._count_date_check.setChecked(True)
            self._count_date_edit.setDate(QDate(value.year, value.month, value.day))

    def selected_count_date(self) -> date | None:
        if not self._count_date_check.isChecked():
            return None
        qdate = self._count_date_edit.date()
        return date(qdate.year(), qdate.month(), qdate.day())

    def _populate_point_combo(
        self,
        combo: QComboBox,
        point_layers: list[QgsVectorLayer],
        preferred_kind: str,
    ) -> None:
        combo.clear()
        combo.addItem("(None)", None)
        selected_index = 0
        for idx, layer in enumerate(point_layers, start=1):
            combo.addItem(layer.name(), layer.id())
            if selected_index == 0 and layer.customProperty(LAYER_KIND_PROPERTY) == preferred_kind:
                selected_index = idx
        combo.setCurrentIndex(selected_index)

    def refresh_layers(self) -> None:
        polygon_layers = list_polygon_layers(self._project)

        self._areas_combo.clear()
        for layer in polygon_layers:
            self._areas_combo.addItem(layer.name(), layer.id())
        non_circle_idx = next(
            (i for i, layer in enumerate(polygon_layers) if "circle" not in layer.name().lower()),
            0,
        )
        if polygon_layers:
            self._areas_combo.setCurrentIndex(non_circle_idx)

        self._circle_combo.clear()
        self._circle_combo.addItem("(None)", None)
        circle_idx = 0
        for idx, layer in enumerate(polygon_layers, start=1):
            self._circle_combo.addItem(layer.name(), layer.id())
            if circle_idx == 0 and "circle" in layer.name().lower():
                circle_idx = idx
        self._circle_combo.setCurrentIndex(circle_idx)

        raster_layers = list_raster_layers(self._project)
        self._basemap_combo.clear()
        self._basemap_combo.addItem("(None)", None)
        for layer in raster_layers:
            self._basemap_combo.addItem(layer.name(), layer.id())
        if raster_layers:
            self._basemap_combo.setCurrentIndex(1)

        point_layers = list_point_layers(self._project)
        self._populate_point_combo(self._hotspots_combo, point_layers, HOTSPOTS_LAYER_KIND)
        self._populate_point_combo(self._recent_combo, point_layers, RECENT_LAYER_KIND)
        self._populate_point_combo(self._notable_combo, point_layers, NOTABLE_LAYER_KIND)

        has_areas = len(polygon_layers) > 0
        self._export_button.setEnabled(has_areas)
        if not has_areas:
            self._status_label.setText("Load a count areas polygon layer first.")
        else:
            self._status_label.setText("")

    def _layer_from_combo(self, combo: QComboBox) -> QgsMapLayer | None:
        layer_id = combo.currentData()
        if not isinstance(layer_id, str):
            return None
        layer = self._project.mapLayer(layer_id)
        return layer if isinstance(layer, QgsMapLayer) else None

    def _vector_layer_from_combo(self, combo: QComboBox) -> QgsVectorLayer | None:
        layer = self._layer_from_combo(combo)
        return layer if isinstance(layer, QgsVectorLayer) else None

    def _on_browse(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Area Maps PDF",
            self.output_path() or "count-area-maps.pdf",
            "PDF Files (*.pdf)",
        )
        if path:
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            self._output_edit.setText(path)

    def _on_export(self) -> None:
        areas_layer = self._vector_layer_from_combo(self._areas_combo)
        if areas_layer is None:
            self._status_label.setText("Select a count areas polygon layer.")
            return

        out_path = self.output_path()
        if not out_path:
            self._status_label.setText("Choose an output PDF file path.")
            return

        try:
            result = export_area_maps_pdf(
                out_path,
                areas_layer,
                circle_layer=self._vector_layer_from_combo(self._circle_combo),
                basemap_layer=self._layer_from_combo(self._basemap_combo),
                hotspots_layer=self._vector_layer_from_combo(self._hotspots_combo),
                recent_layer=self._vector_layer_from_combo(self._recent_combo),
                notable_layer=self._vector_layer_from_combo(self._notable_combo),
                count_date=self.selected_count_date(),
                reference_date=self._reference_date,
                project=self._project,
                tag_layers=True,
            )
        except (ValueError, RuntimeError, OSError) as exc:
            self._status_label.setText(str(exc))
            return

        self.last_result = result
        page_noun = "page" if result.page_count == 1 else "pages"
        self._status_label.setText(
            f"Exported {result.page_count} {page_noun} to {result.output_path}."
        )
