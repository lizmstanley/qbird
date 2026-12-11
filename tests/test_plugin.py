from qgis.PyQt.QtWidgets import QAction

from qbird import classFactory
from qbird.plugin import (
    CIRCLE_ACTION_NAME,
    COVERAGE_ACTION_NAME,
    EXPORT_MAPS_ACTION_NAME,
    LOAD_HOTSPOTS_ACTION_TEXT,
    MENU_NAME,
    NOTABLE_SIGHTINGS_ACTION_NAME,
    RECENT_SIGHTINGS_ACTION_NAME,
    SETTINGS_ACTION_TEXT,
    SUMMARY_ACTION_NAME,
)


class FakeIface:
    """Records what the plugin adds to and removes from the QGIS interface."""

    def __init__(self) -> None:
        self.toolbar_actions: list[QAction] = []
        self.menu_actions: list[tuple[str, QAction]] = []

    def mainWindow(self) -> None:
        return None

    def mapCanvas(self) -> None:
        return None

    def addToolBarIcon(self, action: QAction) -> None:
        self.toolbar_actions.append(action)

    def removeToolBarIcon(self, action: QAction) -> None:
        self.toolbar_actions.remove(action)

    def addPluginToMenu(self, menu: str, action: QAction) -> None:
        self.menu_actions.append((menu, action))

    def removePluginMenu(self, menu: str, action: QAction) -> None:
        self.menu_actions.remove((menu, action))


def test_init_gui_adds_actions_to_toolbar_and_plugin_menu() -> None:
    iface = FakeIface()

    classFactory(iface).initGui()

    assert [action.text() for action in iface.toolbar_actions] == [
        LOAD_HOTSPOTS_ACTION_TEXT,
        CIRCLE_ACTION_NAME,
        COVERAGE_ACTION_NAME,
        SUMMARY_ACTION_NAME,
        EXPORT_MAPS_ACTION_NAME,
    ]
    assert [(menu, action.text()) for menu, action in iface.menu_actions] == [
        (MENU_NAME, LOAD_HOTSPOTS_ACTION_TEXT),
        (MENU_NAME, RECENT_SIGHTINGS_ACTION_NAME),
        (MENU_NAME, NOTABLE_SIGHTINGS_ACTION_NAME),
        (MENU_NAME, CIRCLE_ACTION_NAME),
        (MENU_NAME, COVERAGE_ACTION_NAME),
        (MENU_NAME, SUMMARY_ACTION_NAME),
        (MENU_NAME, EXPORT_MAPS_ACTION_NAME),
        (MENU_NAME, SETTINGS_ACTION_TEXT),
    ]


def test_unload_removes_everything_init_gui_added() -> None:
    iface = FakeIface()
    plugin = classFactory(iface)
    plugin.initGui()

    plugin.unload()

    assert iface.toolbar_actions == []
    assert iface.menu_actions == []
