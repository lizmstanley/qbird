from pathlib import Path

from qgis.gui import QgisInterface
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from qbird.circle_dialog import CountCircleDialog
from qbird.settings_dialog import EbirdSettingsDialog

PLUGIN_NAME = "QBird"
CIRCLE_ACTION_NAME = "Draw CBC Count Circle"
MENU_NAME = "&QBird"
ICON_PATH = Path(__file__).parent / "icon.svg"


class QBirdPlugin:
    def __init__(self, iface: QgisInterface) -> None:
        self._iface = iface
        self._action: QAction | None = None
        self._circle_action: QAction | None = None
        self._circle_dialog: CountCircleDialog | None = None

    def initGui(self) -> None:
        self._action = QAction(QIcon(str(ICON_PATH)), PLUGIN_NAME, self._iface.mainWindow())
        self._action.triggered.connect(self.open_settings)
        self._iface.addToolBarIcon(self._action)
        self._iface.addPluginToMenu(MENU_NAME, self._action)

        self._circle_action = QAction(
            QIcon(str(ICON_PATH)),
            CIRCLE_ACTION_NAME,
            self._iface.mainWindow(),
        )
        self._circle_action.triggered.connect(self.open_count_circle_dialog)
        self._iface.addToolBarIcon(self._circle_action)
        self._iface.addPluginToMenu(MENU_NAME, self._circle_action)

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

    def unload(self) -> None:
        if self._circle_dialog is not None:
            self._circle_dialog.close()
            self._circle_dialog.deleteLater()
            self._circle_dialog = None
        for action in (self._action, self._circle_action):
            if action is None:
                continue
            self._iface.removePluginMenu(MENU_NAME, action)
            self._iface.removeToolBarIcon(action)
            action.deleteLater()
        self._action = None
        self._circle_action = None
