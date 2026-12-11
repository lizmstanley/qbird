from __future__ import annotations

from qgis.core import (
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QMetaType

from qbird.core.birding_schema.count_circle_schema import CountCircle
from qbird.core.circle import (
    CBC_DIAMETER_MILES,
    CBC_RADIUS_MILES,
    DEFAULT_NUM_VERTICES,
    build_count_circle_ring,
)


def create_count_circle_layer(
    circle: CountCircle,
    *,
    layer_name: str | None = None,
    num_vertices: int = DEFAULT_NUM_VERTICES,
) -> QgsVectorLayer:
    ring = build_count_circle_ring(circle, num_vertices=num_vertices)
    name = layer_name or f"CBC Count Circle ({circle.center.lat:.4f}, {circle.center.lng:.4f})"

    layer = QgsVectorLayer("Polygon?crs=EPSG:4326", name, "memory")
    provider = layer.dataProvider()
    provider.addAttributes(
        [
            QgsField("center_lat", QMetaType.Type.Double),
            QgsField("center_lng", QMetaType.Type.Double),
            QgsField("diameter_miles", QMetaType.Type.Double),
            QgsField("radius_miles", QMetaType.Type.Double),
        ]
    )
    layer.updateFields()

    polygon = [[QgsPointXY(point.lng, point.lat) for point in ring]]
    feature = QgsFeature(layer.fields())
    feature.setGeometry(QgsGeometry.fromPolygonXY(polygon))
    feature.setAttributes(
        [
            circle.center.lat,
            circle.center.lng,
            CBC_DIAMETER_MILES,
            CBC_RADIUS_MILES,
        ]
    )
    provider.addFeatures([feature])
    layer.updateExtents()
    return layer


def add_count_circle_layer(
    circle: CountCircle,
    *,
    project: QgsProject | None = None,
    layer_name: str | None = None,
    num_vertices: int = DEFAULT_NUM_VERTICES,
) -> QgsVectorLayer:
    layer = create_count_circle_layer(
        circle,
        layer_name=layer_name,
        num_vertices=num_vertices,
    )
    target_project = project if project is not None else QgsProject.instance()
    target_project.addMapLayer(layer)
    return layer
