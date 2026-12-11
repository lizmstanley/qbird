from __future__ import annotations

from pathlib import Path

from qgis.gui import QgisInterface
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QDialog, QMessageBox

from qbird.area_summary_dialog import CountAreaSummaryDialog
from qbird.auth import EbirdAuthStorageError, EbirdKeyStore
from qbird.circle_dialog import CountCircleDialog
from qbird.core.ebird import EbirdClient, EbirdError
from qbird.core.geo import AreaTooLargeError
from qbird.coverage_dialog import CountAreaCoverageDialog
from qbird.hotspots import (
    LoadHotspotsDialog,
    load_hotspots_for_map_view,
    load_hotspots_for_polygon_layer,
)
from qbird.map_export_dialog import ExportAreaMapsDialog
from qbird.settings_dialog import EbirdSettingsDialog
from qbird.sightings import run_sightings_action

PLUGIN_NAME = "QBird"
CIRCLE_ACTION_NAME = "Draw CBC Count Circle"
COVERAGE_ACTION_NAME = "Check Count Area Coverage"
SUMMARY_ACTION_NAME = "Count Area Summary"
EXPORT_MAPS_ACTION_NAME = "Export Area Maps"
MENU_NAME = "&QBird"
LOAD_HOTSPOTS_ACTION_TEXT = "Load eBird Hotspots..."
RECENT_SIGHTINGS_ACTION_NAME = "Load Recent Sightings"
NOTABLE_SIGHTINGS_ACTION_NAME = "Load Notable Sightings"
SETTINGS_ACTION_TEXT = "eBird Settings..."
ICON_PATH = Path(__file__).parent / "icon.svg"


class QBirdPlugin:
    def __init__(self, iface: QgisInterface) -> None:
        self._iface = iface
        self._toolbar_actions: list[QAction] = []
        self._menu_actions: list[QAction] = []
        self._circle_dialog: CountCircleDialog | None = None
        self._coverage_dialog: CountAreaCoverageDialog | None = None
        self._summary_dialog: CountAreaSummaryDialog | None = None
        self._export_maps_dialog: ExportAreaMapsDialog | None = None

    def initGui(self) -> None:
        icon = QIcon(str(ICON_PATH))
        parent = self._iface.mainWindow()

        hotspots_action = QAction(icon, LOAD_HOTSPOTS_ACTION_TEXT, parent)
        hotspots_action.triggered.connect(self.load_hotspots)
        self._iface.addToolBarIcon(hotspots_action)
        self._iface.addPluginToMenu(MENU_NAME, hotspots_action)
        self._toolbar_actions.append(hotspots_action)
        self._menu_actions.append(hotspots_action)

        recent_sightings_action = QAction(icon, RECENT_SIGHTINGS_ACTION_NAME, parent)
        recent_sightings_action.triggered.connect(self.load_recent_sightings)
        self._iface.addPluginToMenu(MENU_NAME, recent_sightings_action)
        self._menu_actions.append(recent_sightings_action)

        notable_sightings_action = QAction(icon, NOTABLE_SIGHTINGS_ACTION_NAME, parent)
        notable_sightings_action.triggered.connect(self.load_notable_sightings)
        self._iface.addPluginToMenu(MENU_NAME, notable_sightings_action)
        self._menu_actions.append(notable_sightings_action)

        circle_action = QAction(icon, CIRCLE_ACTION_NAME, parent)
        circle_action.triggered.connect(self.open_count_circle_dialog)
        self._iface.addToolBarIcon(circle_action)
        self._iface.addPluginToMenu(MENU_NAME, circle_action)
        self._toolbar_actions.append(circle_action)
        self._menu_actions.append(circle_action)

        coverage_action = QAction(icon, COVERAGE_ACTION_NAME, parent)
        coverage_action.triggered.connect(self.open_coverage_dialog)
        self._iface.addToolBarIcon(coverage_action)
        self._iface.addPluginToMenu(MENU_NAME, coverage_action)
        self._toolbar_actions.append(coverage_action)
        self._menu_actions.append(coverage_action)

        summary_action = QAction(icon, SUMMARY_ACTION_NAME, parent)
        summary_action.triggered.connect(self.open_area_summary_dialog)
        self._iface.addToolBarIcon(summary_action)
        self._iface.addPluginToMenu(MENU_NAME, summary_action)
        self._toolbar_actions.append(summary_action)
        self._menu_actions.append(summary_action)

        export_maps_action = QAction(icon, EXPORT_MAPS_ACTION_NAME, parent)
        export_maps_action.triggered.connect(self.open_export_maps_dialog)
        self._iface.addToolBarIcon(export_maps_action)
        self._iface.addPluginToMenu(MENU_NAME, export_maps_action)
        self._toolbar_actions.append(export_maps_action)
        self._menu_actions.append(export_maps_action)

        settings_action = QAction(icon, SETTINGS_ACTION_TEXT, parent)
        settings_action.triggered.connect(self.open_settings)
        self._iface.addPluginToMenu(MENU_NAME, settings_action)
        self._menu_actions.append(settings_action)

    def load_hotspots(self) -> None:
        parent = self._iface.mainWindow()
        try:
            api_key = EbirdKeyStore().get_key()
        except EbirdAuthStorageError as exc:
            QMessageBox.warning(parent, PLUGIN_NAME, str(exc))
            return

        if not api_key:
            QMessageBox.information(
                parent,
                PLUGIN_NAME,
                "Configure your eBird API key in QBird > eBird Settings before loading hotspots.",
            )
            return

        dialog = LoadHotspotsDialog(parent)
        if dialog.exec_() != QDialog.Accepted:
            return

        client = EbirdClient(api_key)
        polygon_layer = dialog.selected_polygon_layer()
        try:
            if polygon_layer is not None:
                load_hotspots_for_polygon_layer(polygon_layer, client)
            else:
                load_hotspots_for_map_view(self._iface, client)
        except (EbirdError, AreaTooLargeError, ValueError) as exc:
            QMessageBox.warning(parent, PLUGIN_NAME, str(exc))

    def load_recent_sightings(self) -> None:
        run_sightings_action(self._iface, kind="recent")

    def load_notable_sightings(self) -> None:
        run_sightings_action(self._iface, kind="notable")

    def open_settings(self) -> None:
        dialog = EbirdSettingsDialog(self._iface.mainWindow())
        dialog.exec_()

    def open_count_circle_dialog(self) -> None:
        if self._circle_dialog is None:
            self._circle_dialog = CountCircleDialog(
                self._iface.mainWindow(),
                map_canvas=self._iface.mapCanvas(),
            )
        self._circle_dialog.show()
        self._circle_dialog.raise_()
        self._circle_dialog.activateWindow()

    def open_coverage_dialog(self) -> None:
        if self._coverage_dialog is None:
            self._coverage_dialog = CountAreaCoverageDialog(self._iface.mainWindow())
        else:
            self._coverage_dialog.refresh_layers()
        self._coverage_dialog.show()
        self._coverage_dialog.raise_()
        self._coverage_dialog.activateWindow()

    def open_area_summary_dialog(self) -> None:
        if self._summary_dialog is None:
            self._summary_dialog = CountAreaSummaryDialog(self._iface.mainWindow())
        else:
            self._summary_dialog.refresh_layers()
        self._summary_dialog.show()
        self._summary_dialog.raise_()
        self._summary_dialog.activateWindow()

    def open_export_maps_dialog(self) -> None:
        if self._export_maps_dialog is None:
            self._export_maps_dialog = ExportAreaMapsDialog(self._iface.mainWindow())
        else:
            self._export_maps_dialog.refresh_layers()
        self._export_maps_dialog.show()
        self._export_maps_dialog.raise_()
        self._export_maps_dialog.activateWindow()

    def unload(self) -> None:
        if self._circle_dialog is not None:
            self._circle_dialog.close()
            self._circle_dialog.deleteLater()
            self._circle_dialog = None
        if self._coverage_dialog is not None:
            self._coverage_dialog.close()
            self._coverage_dialog.deleteLater()
            self._coverage_dialog = None
        if self._summary_dialog is not None:
            self._summary_dialog.close()
            self._summary_dialog.deleteLater()
            self._summary_dialog = None
        if self._export_maps_dialog is not None:
            self._export_maps_dialog.close()
            self._export_maps_dialog.deleteLater()
            self._export_maps_dialog = None
        for action in self._menu_actions:
            self._iface.removePluginMenu(MENU_NAME, action)
        for action in self._toolbar_actions:
            self._iface.removeToolBarIcon(action)
        for action in self._menu_actions:
            action.deleteLater()
        self._toolbar_actions.clear()
        self._menu_actions.clear()
