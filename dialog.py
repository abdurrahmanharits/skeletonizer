import os
import re

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
)
from qgis.core import QgsMapLayerProxyModel
from qgis.gui import QgsFileWidget, QgsMapLayerComboBox


class SkeletonizerDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Harits Skeletonizer")
        self.resize(560, 0)

        layout = QVBoxLayout(self)

        note_label = QLabel(
            "Build centerline skeletons from polygon layers. "
            "Step distance assumes the input CRS uses meter-like units."
        )
        note_label.setWordWrap(True)
        note_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        layout.addWidget(note_label)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.layer_combo = QgsMapLayerComboBox()
        self.layer_combo.setFilters(QgsMapLayerProxyModel.PolygonLayer)
        self.layer_combo.layerChanged.connect(self._suggest_output_path)
        form.addRow("Input polygon layer", self.layer_combo)

        self.output_widget = QgsFileWidget()
        self.output_widget.setFilter(
            "GeoPackage (*.gpkg);;Shapefile (*.shp);;GeoJSON (*.geojson *.json)"
        )
        if hasattr(QgsFileWidget, "SaveFile"):
            self.output_widget.setStorageMode(QgsFileWidget.SaveFile)
        form.addRow("Output dataset", self.output_widget)

        self.step_spin = QDoubleSpinBox()
        self.step_spin.setRange(0.1, 100000.0)
        self.step_spin.setDecimals(2)
        self.step_spin.setValue(5.0)
        self.step_spin.setSuffix(" m")
        form.addRow("Step distance", self.step_spin)

        self.simplify_spin = QDoubleSpinBox()
        self.simplify_spin.setRange(0.0, 1000.0)
        self.simplify_spin.setDecimals(3)
        self.simplify_spin.setValue(0.1)
        self.simplify_spin.setSuffix(" m")
        form.addRow("Simplify tolerance", self.simplify_spin)

        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(0, 86400)
        self.timeout_spin.setValue(300)
        self.timeout_spin.setSuffix(" s")
        self.timeout_spin.setSpecialValueText("No limit")
        form.addRow("Max time per feature", self.timeout_spin)

        self.add_to_project = QCheckBox("Add saved output to the current project")
        self.add_to_project.setChecked(True)
        form.addRow("", self.add_to_project)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def set_layer(self, layer):
        if hasattr(self.layer_combo, "setLayer"):
            self.layer_combo.setLayer(layer)
        elif hasattr(self.layer_combo, "setCurrentLayer"):
            self.layer_combo.setCurrentLayer(layer)
        self._suggest_output_path(layer)

    def parameters(self):
        timeout_value = self.timeout_spin.value()
        return {
            "layer": self.layer_combo.currentLayer(),
            "output_path": self.output_widget.filePath(),
            "step_distance": self.step_spin.value(),
            "simplify_tolerance": self.simplify_spin.value(),
            "max_feature_time": float(timeout_value) if timeout_value else 0.0,
            "add_to_project": self.add_to_project.isChecked(),
        }

    def _suggest_output_path(self, layer):
        if layer is None or self.output_widget.filePath():
            return

        safe_name = re.sub(r"[^A-Za-z0-9_]+", "_", layer.name()).strip("_")
        if not safe_name:
            safe_name = "skeleton"

        suggested_path = os.path.join(
            os.path.expanduser("~"),
            "{0}_skeleton.gpkg".format(safe_name),
        )
        self.output_widget.setFilePath(suggested_path)
