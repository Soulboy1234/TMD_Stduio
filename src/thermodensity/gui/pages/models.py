"""Registry metadata and persistent desktop enable preferences."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QSplitter, QVBoxLayout, QWidget

from thermodensity.gui.pages.simulation import RUNNABLE
from thermodensity.gui.widgets.inputs import display_json, label, text_box
from thermodensity.models.base import ModelMetadata


class ModelsPage(QWidget):
    changed = Signal(str, bool)

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.addWidget(label("勾选模型以加入模拟选择。experimental 模型供本地研究使用。"))
        splitter = QSplitter()
        self.catalog = QListWidget()
        self.info = text_box()
        splitter.addWidget(self.catalog)
        splitter.addWidget(self.info)
        splitter.setSizes([320, 700])
        layout.addWidget(splitter, 1)
        self.entries: tuple[ModelMetadata, ...] = ()
        self.catalog.currentRowChanged.connect(self._show)
        self.catalog.itemChanged.connect(self._changed)

    def set_models(self, metadata: tuple[ModelMetadata, ...], disabled: set[str]) -> None:
        self.entries = metadata
        self.catalog.blockSignals(True)
        self.catalog.clear()
        for meta in metadata:
            item = QListWidgetItem(f"{meta.model_name} · {meta.status}")
            item.setData(Qt.ItemDataRole.UserRole, meta.model_id)
            if meta.status in RUNNABLE:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(
                    Qt.CheckState.Unchecked if meta.model_id in disabled else Qt.CheckState.Checked
                )
            self.catalog.addItem(item)
        self.catalog.blockSignals(False)
        self.catalog.setCurrentRow(0)

    def _changed(self, item: QListWidgetItem) -> None:
        self.changed.emit(
            item.data(Qt.ItemDataRole.UserRole), item.checkState() == Qt.CheckState.Checked
        )

    def _show(self, index: int) -> None:
        if index < 0:
            self.info.clear()
            return
        meta = self.entries[index]
        self.info.setPlainText(
            display_json(
                {
                    "模型": meta.model_name,
                    "版本": meta.model_version,
                    "包": meta.package_name,
                    "包版本": meta.package_version,
                    "几何高度 km": meta.valid_altitude_range,
                    "状态": meta.status,
                    "许可": meta.license_status,
                    "验证": meta.validation_status,
                    "代码": meta.source_code,
                    "引用": meta.reference,
                    "驱动提供方": meta.driver_provider,
                    "原生 Automatic": meta.native_automatic_supported,
                    "模式": sorted(meta.supported_driver_modes),
                    "选项": meta.model_options,
                    "必需驱动": [
                        (req.name, req.unit, req.description) for req in meta.required_drivers
                    ],
                    "可选驱动": [
                        (req.name, req.unit, req.description) for req in meta.optional_drivers
                    ],
                }
            )
        )
