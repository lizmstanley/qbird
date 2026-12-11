from __future__ import annotations

from collections.abc import Callable

from qgis.core import QgsProject, QgsVectorLayer, QgsWkbTypes
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from qbird.area_coverage import CoverageReport, check_count_area_coverage


def list_polygon_layers(project: QgsProject) -> list[QgsVectorLayer]:
    layers: list[QgsVectorLayer] = []
    for layer in project.mapLayers().values():
        if (
            isinstance(layer, QgsVectorLayer)
            and layer.isValid()
            and layer.geometryType() == QgsWkbTypes.GeometryType.PolygonGeometry
        ):
            layers.append(layer)
    return layers


class CountAreaCoverageDialog(QDialog):  # type: ignore[misc]
    """Dialog for checking count area polygons against a CBC count circle."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        project: QgsProject | None = None,
        run_check: Callable[[QgsVectorLayer, QgsVectorLayer], CoverageReport] | None = None,
    ) -> None:
        super().__init__(parent)
        self._project = project if project is not None else QgsProject.instance()
        self._run_check = (
            run_check
            if run_check is not None
            else lambda areas, circle: check_count_area_coverage(
                areas,
                circle,
                project=self._project,
            )
        )
        self.last_report: CoverageReport | None = None

        self.setWindowTitle("Check Count Area Coverage")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)

        intro = QLabel(
            "Pick a polygon layer of count areas (KML, KMZ, or any loaded polygon layer) "
            "and your CBC count circle layer. QBird clips the areas to the circle and "
            "reports any gaps or overlaps."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self._areas_combo = QComboBox()
        self._circle_combo = QComboBox()
        form.addRow("Count Areas Layer:", self._areas_combo)
        form.addRow("Count Circle Layer:", self._circle_combo)
        layout.addLayout(form)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        self._button_box = QDialogButtonBox(QDialogButtonBox.Close)
        self._check_button = QPushButton("Check Coverage")
        self._check_button.clicked.connect(self._on_check)
        self._button_box.addButton(self._check_button, QDialogButtonBox.ActionRole)
        self._button_box.rejected.connect(self.reject)
        layout.addWidget(self._button_box)

        self.refresh_layers()

    @property
    def status_text(self) -> str:
        return str(self._status_label.text())

    def refresh_layers(self) -> None:
        self._areas_combo.clear()
        self._circle_combo.clear()
        polygon_layers = list_polygon_layers(self._project)

        for layer in polygon_layers:
            self._areas_combo.addItem(layer.name(), layer.id())
            self._circle_combo.addItem(layer.name(), layer.id())

        circle_index = next(
            (i for i, layer in enumerate(polygon_layers) if "circle" in layer.name().lower()),
            -1,
        )
        if circle_index >= 0:
            self._circle_combo.setCurrentIndex(circle_index)
            other_index = next(
                (i for i in range(len(polygon_layers)) if i != circle_index),
                circle_index,
            )
            self._areas_combo.setCurrentIndex(other_index)

        has_layers = len(polygon_layers) >= 1
        self._check_button.setEnabled(has_layers)
        if not has_layers:
            self._status_label.setText(
                "Load a count areas polygon layer and a count circle layer first."
            )
        else:
            self._status_label.setText("")

    def selected_areas_layer(self) -> QgsVectorLayer | None:
        layer_id = self._areas_combo.currentData()
        if not isinstance(layer_id, str):
            return None
        layer = self._project.mapLayer(layer_id)
        return layer if isinstance(layer, QgsVectorLayer) else None

    def selected_circle_layer(self) -> QgsVectorLayer | None:
        layer_id = self._circle_combo.currentData()
        if not isinstance(layer_id, str):
            return None
        layer = self._project.mapLayer(layer_id)
        return layer if isinstance(layer, QgsVectorLayer) else None

    def _on_check(self) -> None:
        areas_layer = self.selected_areas_layer()
        circle_layer = self.selected_circle_layer()
        if areas_layer is None or circle_layer is None:
            self._status_label.setText("Select both a count areas layer and a count circle layer.")
            return
        if areas_layer.id() == circle_layer.id():
            self._status_label.setText(
                "Count areas layer and count circle layer must be different layers."
            )
            return

        try:
            report = self._run_check(areas_layer, circle_layer)
        except ValueError as exc:
            self._status_label.setText(str(exc))
            return

        self.last_report = report
        self._status_label.setText(report.summary)
