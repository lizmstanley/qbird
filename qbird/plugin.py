from pathlib import Path

from qgis.gui import QgisInterface
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from qbird.settings_dialog import EbirdSettingsDialog

PLUGIN_NAME = "QBird"
MENU_NAME = "&QBird"
ICON_PATH = Path(__file__).parent / "icon.svg"


class QBirdPlugin:
    def __init__(self, iface: QgisInterface) -> None:
        self._iface = iface
        self._action: QAction | None = None

    def initGui(self) -> None:
        self._action = QAction(QIcon(str(ICON_PATH)), PLUGIN_NAME, self._iface.mainWindow())
        self._action.triggered.connect(self.open_settings)
        self._iface.addToolBarIcon(self._action)
        self._iface.addPluginToMenu(MENU_NAME, self._action)

    def open_settings(self) -> None:
        dialog = EbirdSettingsDialog(self._iface.mainWindow())
        dialog.exec_()

    def unload(self) -> None:
        if self._action is None:
            return
        self._iface.removePluginMenu(MENU_NAME, self._action)
        self._iface.removeToolBarIcon(self._action)
        self._action.deleteLater()
        self._action = None
