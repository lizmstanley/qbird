from __future__ import annotations

from collections.abc import Callable

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)
from qgis.gui import QgsMapCanvas, QgsMapTool, QgsMapToolEmitPoint
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QCloseEvent
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from qbird.circle_layer import add_count_circle_layer
from qbird.core.birding_schema.count_circle_schema import CountCircle
from qbird.core.birding_schema.lat_lng_schema import LatLng
from qbird.core.circle import validate_center

WGS84_CRS_ID = "EPSG:4326"


def canvas_point_to_wgs84(
    point: QgsPointXY,
    source_crs: QgsCoordinateReferenceSystem,
    project: QgsProject | None = None,
) -> LatLng:
    wgs84 = QgsCoordinateReferenceSystem(WGS84_CRS_ID)
    if source_crs.isValid() and source_crs != wgs84:
        target_project = project if project is not None else QgsProject.instance()
        transform = QgsCoordinateTransform(source_crs, wgs84, target_project)
        transformed = transform.transform(point)
        return LatLng(lat=float(transformed.y()), lng=float(transformed.x()))
    return LatLng(lat=float(point.y()), lng=float(point.x()))


class CountCircleDialog(QDialog):  # type: ignore[misc]
    """Dialog for drawing a 15-mile Christmas Bird Count circle from its center."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        map_canvas: QgsMapCanvas | None = None,
        project: QgsProject | None = None,
        add_layer: Callable[[CountCircle], QgsVectorLayer] | None = None,
    ) -> None:
        super().__init__(parent)
        self._map_canvas = map_canvas
        self._project = project if project is not None else QgsProject.instance()
        self._add_layer = (
            add_layer
            if add_layer is not None
            else lambda circle: add_count_circle_layer(circle, project=self._project)
        )
        self._map_tool: QgsMapToolEmitPoint | None = None
        self._previous_map_tool: QgsMapTool | None = None
        self._restoring_map_tool = False
        self.created_layer: QgsVectorLayer | None = None

        self.setWindowTitle("Draw CBC Count Circle")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)

        intro = QLabel(
            "Enter the circle center coordinates (WGS84 latitude and longitude) "
            "or pick a point on the map. Every CBC count circle is 15 miles across."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self._lat_input = QLineEdit()
        self._lat_input.setPlaceholderText("e.g. 44.5")
        self._lng_input = QLineEdit()
        self._lng_input.setPlaceholderText("e.g. -93.0")
        form.addRow("Latitude:", self._lat_input)
        form.addRow("Longitude:", self._lng_input)
        layout.addLayout(form)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        action_row = QHBoxLayout()
        self._pick_button = QPushButton("Pick on Map")
        self._pick_button.setEnabled(self._map_canvas is not None)
        self._pick_button.clicked.connect(self._on_pick_on_map)
        action_row.addWidget(self._pick_button)
        action_row.addStretch()

        self._button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        ok_button = self._button_box.button(QDialogButtonBox.Ok)
        if ok_button is not None:
            ok_button.setText("Draw Circle")
        self._button_box.accepted.connect(self._on_draw)
        self._button_box.rejected.connect(self.reject)
        action_row.addWidget(self._button_box)
        layout.addLayout(action_row)

    @property
    def status_text(self) -> str:
        return str(self._status_label.text())

    @property
    def latitude_text(self) -> str:
        return str(self._lat_input.text())

    @property
    def longitude_text(self) -> str:
        return str(self._lng_input.text())

    def set_center(self, center: LatLng) -> None:
        self._lat_input.setText(f"{center.lat:.6f}")
        self._lng_input.setText(f"{center.lng:.6f}")

    def _on_pick_on_map(self) -> None:
        if self._map_canvas is None:
            return
        self._previous_map_tool = self._map_canvas.mapTool()
        self._map_tool = QgsMapToolEmitPoint(self._map_canvas)
        self._map_tool.canvasClicked.connect(self._on_map_clicked)
        self._map_tool.deactivated.connect(self._on_map_tool_deactivated)
        self._map_canvas.setMapTool(self._map_tool)
        self._status_label.setText("Click on the map to set the circle center.")
        self.hide()

    def _on_map_clicked(self, point: QgsPointXY, _button: Qt.MouseButton) -> None:
        try:
            if self._map_canvas is not None:
                source_crs = self._map_canvas.mapSettings().destinationCrs()
                center = canvas_point_to_wgs84(point, source_crs, self._project)
                self.set_center(center)
                self._status_label.setText("")
        except QgsCsException as exc:
            self._status_label.setText(f"Could not convert map point to WGS84: {exc}")
        finally:
            self._restore_map_tool()
            self.show()
            self.raise_()
            self.activateWindow()

    def _on_map_tool_deactivated(self) -> None:
        if self._restoring_map_tool:
            return
        self._map_tool = None
        self._previous_map_tool = None
        self.show()
        self.raise_()
        self.activateWindow()

    def _restore_map_tool(self) -> None:
        if self._map_canvas is not None and self._map_tool is not None:
            self._restoring_map_tool = True
            try:
                if self._previous_map_tool is not None:
                    self._map_canvas.setMapTool(self._previous_map_tool)
                else:
                    self._map_canvas.unsetMapTool(self._map_tool)
            finally:
                self._restoring_map_tool = False
        self._map_tool = None
        self._previous_map_tool = None

    def _parse_center(self) -> LatLng:
        lat_raw = self._lat_input.text().strip()
        lng_raw = self._lng_input.text().strip()
        if not lat_raw or not lng_raw:
            raise ValueError("Enter both latitude and longitude.")
        try:
            lat = float(lat_raw)
            lng = float(lng_raw)
        except ValueError as exc:
            raise ValueError("Latitude and longitude must be valid numbers.") from exc
        center = LatLng(lat=lat, lng=lng)
        validate_center(center)
        return center

    def _on_draw(self) -> None:
        try:
            center = self._parse_center()
        except ValueError as exc:
            self._status_label.setText(str(exc))
            return

        self._restore_map_tool()
        self.created_layer = self._add_layer(CountCircle(center=center))
        self.accept()

    def reject(self) -> None:
        self._restore_map_tool()
        super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._restore_map_tool()
        super().closeEvent(event)
