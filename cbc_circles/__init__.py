from qgis.gui import QgisInterface

from .plugin import CbcCirclesPlugin


def classFactory(iface: QgisInterface) -> CbcCirclesPlugin:
    return CbcCirclesPlugin(iface)
