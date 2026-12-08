from qgis.PyQt.QtWidgets import QAction

from cbc_circles import classFactory
from cbc_circles.plugin import MENU_NAME, PLUGIN_NAME


class FakeIface:
    """Records what the plugin adds to and removes from the QGIS interface."""

    def __init__(self) -> None:
        self.toolbar_actions: list[QAction] = []
        self.menu_actions: list[tuple[str, QAction]] = []

    def mainWindow(self) -> None:
        return None

    def addToolBarIcon(self, action: QAction) -> None:
        self.toolbar_actions.append(action)

    def removeToolBarIcon(self, action: QAction) -> None:
        self.toolbar_actions.remove(action)

    def addPluginToMenu(self, menu: str, action: QAction) -> None:
        self.menu_actions.append((menu, action))

    def removePluginMenu(self, menu: str, action: QAction) -> None:
        self.menu_actions.remove((menu, action))


def test_init_gui_adds_one_action_to_toolbar_and_plugin_menu() -> None:
    iface = FakeIface()

    classFactory(iface).initGui()

    assert len(iface.toolbar_actions) == 1
    action = iface.toolbar_actions[0]
    assert action.text() == PLUGIN_NAME
    assert iface.menu_actions == [(MENU_NAME, action)]


def test_unload_removes_everything_init_gui_added() -> None:
    iface = FakeIface()
    plugin = classFactory(iface)
    plugin.initGui()

    plugin.unload()

    assert iface.toolbar_actions == []
    assert iface.menu_actions == []
