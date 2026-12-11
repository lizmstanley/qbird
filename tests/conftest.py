import gc
import os
from collections.abc import Iterator

import pytest

# Lets QGIS start without a display, locally and in CI.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qgis.core import QgsApplication, QgsProject  # noqa: E402 - must import after QT_QPA_PLATFORM is set


@pytest.fixture(scope="session", autouse=True)
def qgis_app() -> Iterator[QgsApplication]:
    app = QgsApplication([], False)
    app.initQgis()
    yield app
    QgsProject.instance().clear()
    app.processEvents()
    gc.collect()
    app.exitQgis()
