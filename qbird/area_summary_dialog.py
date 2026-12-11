from __future__ import annotations

from datetime import date

from qgis.core import QgsProject, QgsVectorLayer, QgsWkbTypes
from qgis.PyQt.QtCore import QDate
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qbird.area_summary import summarize_layers_by_area
from qbird.core.area_summary import AreaSummary, format_hotspots_cell, format_species_cell
from qbird.core.ebird import EBIRD_SITE_URL
from qbird.coverage_dialog import list_polygon_layers
from qbird.hotspots import HOTSPOTS_LAYER_KIND, LAYER_KIND_PROPERTY
from qbird.sightings import NOTABLE_LAYER_KIND, RECENT_LAYER_KIND

_BASE_COLUMNS = (
    "Count Area",
    "Hotspots (ranked)",
    "Last 7 Days Species",
    "Notable Sightings",
)
_COUNT_WEEK_COLUMN = "Count Week Species"


def list_point_layers(project: QgsProject) -> list[QgsVectorLayer]:
    layers: list[QgsVectorLayer] = []
    for layer in project.mapLayers().values():
        if (
            isinstance(layer, QgsVectorLayer)
            and layer.isValid()
            and layer.geometryType() == QgsWkbTypes.GeometryType.PointGeometry
        ):
            layers.append(layer)
    return layers


class CountAreaSummaryDialog(QDialog):  # type: ignore[misc]
    """Dialog that tags hotspots/sightings by count area and shows a per-area summary table."""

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
        self.last_summaries: list[AreaSummary] = []

        self.setWindowTitle("Count Area Summary")
        self.setMinimumSize(760, 480)

        layout = QVBoxLayout(self)

        intro = QLabel(
            "Tag eBird hotspots and sightings with the count area they fall in and view a "
            "per-area summary of ranked hotspots, last 7 days species, notable sightings, "
            "and optional count-week species."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self._areas_combo = QComboBox()
        self._hotspots_combo = QComboBox()
        self._recent_combo = QComboBox()
        self._notable_combo = QComboBox()
        form.addRow("Count Areas Layer:", self._areas_combo)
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

        layout.addLayout(form)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        self.table = QTableWidget(0, len(_BASE_COLUMNS))
        self.table.setHorizontalHeaderLabels(list(_BASE_COLUMNS))
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setWordWrap(True)
        header = self.table.horizontalHeader()
        if header is not None:
            header.setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)

        self.attribution_label = QLabel(
            f'eBird data from <a href="{EBIRD_SITE_URL}">eBird.org</a> — non-commercial use only.'
        )
        self.attribution_label.setOpenExternalLinks(True)
        self.attribution_label.setWordWrap(True)
        layout.addWidget(self.attribution_label)

        self._button_box = QDialogButtonBox(QDialogButtonBox.Close)
        self._summarize_button = QPushButton("Summarize Areas")
        self._summarize_button.clicked.connect(self._on_summarize)
        self._button_box.addButton(self._summarize_button, QDialogButtonBox.ActionRole)
        self._button_box.rejected.connect(self.reject)
        layout.addWidget(self._button_box)

        self.refresh_layers()

    @property
    def status_text(self) -> str:
        return str(self._status_label.text())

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
        self._areas_combo.clear()
        polygon_layers = list_polygon_layers(self._project)
        for layer in polygon_layers:
            self._areas_combo.addItem(layer.name(), layer.id())

        non_circle_idx = next(
            (i for i, layer in enumerate(polygon_layers) if "circle" not in layer.name().lower()),
            0,
        )
        if polygon_layers:
            self._areas_combo.setCurrentIndex(non_circle_idx)

        point_layers = list_point_layers(self._project)
        self._populate_point_combo(self._hotspots_combo, point_layers, HOTSPOTS_LAYER_KIND)
        self._populate_point_combo(self._recent_combo, point_layers, RECENT_LAYER_KIND)
        self._populate_point_combo(self._notable_combo, point_layers, NOTABLE_LAYER_KIND)

        has_areas = len(polygon_layers) > 0
        self._summarize_button.setEnabled(has_areas)
        if not has_areas:
            self._status_label.setText("Load a count areas polygon layer first.")
        else:
            self._status_label.setText("")

    def _layer_from_combo(self, combo: QComboBox) -> QgsVectorLayer | None:
        layer_id = combo.currentData()
        if not isinstance(layer_id, str):
            return None
        layer = self._project.mapLayer(layer_id)
        return layer if isinstance(layer, QgsVectorLayer) else None

    def selected_areas_layer(self) -> QgsVectorLayer | None:
        return self._layer_from_combo(self._areas_combo)

    def _populate_table(self, summaries: list[AreaSummary], *, show_count_week: bool) -> None:
        columns = list(_BASE_COLUMNS)
        if show_count_week:
            columns.append(_COUNT_WEEK_COLUMN)

        self.table.clearContents()
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.setRowCount(len(summaries))

        for row, summary in enumerate(summaries):
            cells = [
                summary.area_name,
                format_hotspots_cell(summary.hotspots),
                format_species_cell(summary.recent_species),
                format_species_cell(summary.notable_species),
            ]
            if show_count_week:
                cells.append(format_species_cell(summary.count_week_species))
            for col, text in enumerate(cells):
                self.table.setItem(row, col, QTableWidgetItem(text))

        self.table.resizeRowsToContents()

    def _on_summarize(self) -> None:
        areas_layer = self.selected_areas_layer()
        if areas_layer is None:
            self._status_label.setText("Select a count areas polygon layer.")
            return

        hotspots_layer = self._layer_from_combo(self._hotspots_combo)
        recent_layer = self._layer_from_combo(self._recent_combo)
        notable_layer = self._layer_from_combo(self._notable_combo)
        count_date = self.selected_count_date()

        try:
            summaries = summarize_layers_by_area(
                areas_layer,
                hotspots_layer=hotspots_layer,
                recent_layer=recent_layer,
                notable_layer=notable_layer,
                count_date=count_date,
                reference_date=self._reference_date,
                project=self._project,
                tag_layers=True,
            )
        except ValueError as exc:
            self._status_label.setText(str(exc))
            return

        self.last_summaries = summaries
        self._populate_table(summaries, show_count_week=count_date is not None)
        area_noun = "area" if len(summaries) == 1 else "areas"
        self._status_label.setText(f"Summarized {len(summaries)} count {area_noun}.")
