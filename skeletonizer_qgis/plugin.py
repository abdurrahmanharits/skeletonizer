import os

from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QApplication, QMessageBox, QProgressDialog
from qgis.core import (
    Qgis,
    QgsFeature,
    QgsGeometry,
    QgsMessageLog,
    QgsProject,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)

from .dialog import SkeletonizerDialog


class SkeletonizerPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.action = None
        self.menu_name = self.tr("&Harits Skeletonizer")

    def tr(self, message):
        return QCoreApplication.translate("HaritsSkeletonizerPlugin", message)

    def initGui(self):
        icon_path = os.path.join(self.plugin_dir, "icon.svg")
        self.action = QAction(
            QIcon(icon_path),
            self.tr("Harits Skeletonizer"),
            self.iface.mainWindow(),
        )
        self.action.setObjectName("haritsSkeletonizerAction")
        self.action.triggered.connect(self.run)
        self.iface.addPluginToMenu(self.menu_name, self.action)
        self.iface.addPluginToVectorMenu(self.menu_name, self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        if self.action is None:
            return

        self.iface.removePluginMenu(self.menu_name, self.action)
        self.iface.removePluginVectorMenu(self.menu_name, self.action)
        self.iface.removeToolBarIcon(self.action)
        self.action = None

    def run(self):
        dialog = SkeletonizerDialog(self.iface.mainWindow())
        active_layer = self.iface.activeLayer()
        if self._is_polygon_layer(active_layer):
            dialog.set_layer(active_layer)

        if not dialog.exec_():
            return

        params = dialog.parameters()
        layer = params["layer"]
        output_path = self._normalize_output_path(params["output_path"])

        if not self._is_polygon_layer(layer):
            self._show_message(
                Qgis.Warning,
                self.tr("Please choose a valid polygon layer."),
            )
            return

        if not output_path:
            self._show_message(
                Qgis.Warning,
                self.tr("Please choose an output file path."),
            )
            return

        try:
            from shapely import wkb as shapely_wkb
            from .core import create_feature_skeleton
        except ImportError as exc:
            QMessageBox.critical(
                self.iface.mainWindow(),
                self.tr("Missing Dependency"),
                self.tr(
                    "This plugin needs Python packages available inside QGIS: {0}"
                ).format(str(exc)),
            )
            return

        self._execute(
            layer=layer,
            output_path=output_path,
            step_distance=params["step_distance"],
            simplify_tolerance=params["simplify_tolerance"],
            max_feature_time=params["max_feature_time"],
            add_to_project=params["add_to_project"],
            shapely_wkb=shapely_wkb,
            create_feature_skeleton=create_feature_skeleton,
        )

    def _execute(
        self,
        layer,
        output_path,
        step_distance,
        simplify_tolerance,
        max_feature_time,
        add_to_project,
        shapely_wkb,
        create_feature_skeleton,
    ):
        feature_total = max(int(layer.featureCount()), 0)
        progress = QProgressDialog(
            self.tr("Creating polygon skeletons..."),
            self.tr("Cancel"),
            0,
            feature_total,
            self.iface.mainWindow(),
        )
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setValue(0)
        progress.show()

        output_layer = self._create_memory_layer(layer, output_path)
        if not output_layer.isValid():
            QMessageBox.critical(
                self.iface.mainWindow(),
                self.tr("Layer Error"),
                self.tr("Could not create the temporary output layer."),
            )
            return
        provider = output_layer.dataProvider()
        provider.addAttributes(layer.fields())
        output_layer.updateFields()

        output_features = []
        timed_out_features = 0
        skipped_features = 0
        empty_features = 0
        canceled = False

        for index, feature in enumerate(layer.getFeatures(), start=1):
            progress.setLabelText(
                self.tr("Processing feature {0}/{1}").format(index, feature_total)
            )
            QApplication.processEvents()

            if progress.wasCanceled():
                canceled = True
                break

            geometry = feature.geometry()
            if geometry is None or geometry.isEmpty():
                empty_features += 1
                skipped_features += 1
                progress.setValue(index)
                continue

            try:
                shapely_geometry = shapely_wkb.loads(bytes(geometry.asWkb()))
                skeleton_geometry, stats = create_feature_skeleton(
                    shapely_geometry,
                    step_distance=step_distance,
                    simplify_tolerance=simplify_tolerance,
                    max_feature_time=max_feature_time,
                )
            except Exception as exc:
                skipped_features += 1
                QgsMessageLog.logMessage(
                    self.tr("Feature {0} skipped: {1}").format(feature.id(), str(exc)),
                    "Harits Skeletonizer",
                    Qgis.Warning,
                )
                progress.setValue(index)
                continue

            if stats["timed_out"]:
                timed_out_features += 1

            if skeleton_geometry.is_empty:
                skipped_features += 1
                progress.setValue(index)
                continue

            output_feature = QgsFeature(output_layer.fields())
            output_feature.setAttributes(feature.attributes())
            output_feature.setGeometry(QgsGeometry.fromWkt(skeleton_geometry.wkt))
            output_features.append(output_feature)
            progress.setValue(index)

        progress.close()

        if canceled:
            self._show_message(
                Qgis.Warning,
                self.tr("Processing canceled. No output dataset was written."),
            )
            return

        if output_features:
            provider.addFeatures(output_features)
            output_layer.updateExtents()

        writer_result = self._write_layer(output_layer, output_path)
        writer_error, writer_message = self._parse_writer_result(writer_result)
        if writer_error != QgsVectorFileWriter.NoError:
            message = self.tr("Failed to write output dataset.")
            if writer_message:
                message = "{0}\n{1}".format(message, writer_message)
            QMessageBox.critical(self.iface.mainWindow(), self.tr("Write Error"), message)
            return

        if add_to_project:
            saved_layer = QgsVectorLayer(output_path, output_layer.name(), "ogr")
            if saved_layer.isValid():
                QgsProject.instance().addMapLayer(saved_layer)

        written_count = len(output_features)
        summary = self.tr(
            "Finished.\n\nWritten features: {0}\nSkipped features: {1}\n"
            "Empty input features: {2}\nTimed-out features: {3}"
        ).format(written_count, skipped_features, empty_features, timed_out_features)
        QMessageBox.information(
            self.iface.mainWindow(),
            self.tr("Harits Skeletonizer"),
            summary,
        )
        self._show_message(
            Qgis.Success,
            self.tr("Skeleton layer saved to {0}").format(output_path),
        )

    def _create_memory_layer(self, source_layer, output_path):
        layer_name = os.path.splitext(os.path.basename(output_path))[0]
        if not layer_name:
            layer_name = "{0}_skeleton".format(source_layer.name())

        uri = "MultiLineString"
        auth_id = source_layer.crs().authid()
        if auth_id:
            uri = "{0}?crs={1}".format(uri, auth_id)

        memory_layer = QgsVectorLayer(uri, layer_name, "memory")
        if hasattr(memory_layer, "setCrs"):
            memory_layer.setCrs(source_layer.crs())
        return memory_layer

    def _write_layer(self, layer, output_path):
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = self._driver_name_for_path(output_path)
        options.fileEncoding = "UTF-8"
        if hasattr(options, "layerName"):
            options.layerName = layer.name()

        return QgsVectorFileWriter.writeAsVectorFormatV3(
            layer,
            output_path,
            QgsProject.instance().transformContext(),
            options,
        )

    def _parse_writer_result(self, result):
        if isinstance(result, tuple):
            writer_error = result[0]
            writer_message = ""
            for item in result[1:]:
                if isinstance(item, str) and item:
                    writer_message = item
                    break
            return writer_error, writer_message

        return result, ""

    def _driver_name_for_path(self, output_path):
        extension = os.path.splitext(output_path)[1].lower()
        if extension == ".shp":
            return "ESRI Shapefile"
        if extension == ".geojson" or extension == ".json":
            return "GeoJSON"
        return "GPKG"

    def _normalize_output_path(self, output_path):
        if not output_path:
            return output_path

        root, extension = os.path.splitext(output_path)
        if extension:
            return output_path

        return "{0}.gpkg".format(root)

    def _is_polygon_layer(self, layer):
        if layer is None or not layer.isValid():
            return False
        return QgsWkbTypes.geometryType(layer.wkbType()) == QgsWkbTypes.PolygonGeometry

    def _show_message(self, level, message):
        self.iface.messageBar().pushMessage(
            self.tr("Harits Skeletonizer"),
            message,
            level=level,
            duration=6,
        )
