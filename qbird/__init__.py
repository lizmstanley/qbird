from qgis.gui import QgisInterface

from .plugin import QBirdPlugin


def classFactory(iface: QgisInterface) -> QBirdPlugin:
    return QBirdPlugin(iface)
