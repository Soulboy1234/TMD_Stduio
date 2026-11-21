"""Desktop preferences with a process environment override for the data root."""

import os
from pathlib import Path

from PySide6.QtCore import QSettings


class DesktopPreferences:
    def __init__(self, storage: QSettings | None = None) -> None:
        self.storage = storage if storage is not None else QSettings("ThermoDensity", "Studio")

    @property
    def root_pinned(self) -> bool:
        return bool(os.environ.get("THERMODENSITY_DATA_ROOT"))

    @property
    def data_root(self) -> Path | None:
        value = self.storage.value("data_root", "", type=str)
        return Path(str(value)) if value else None

    def set_data_root(self, path: Path) -> None:
        self.storage.setValue("data_root", str(path))
        self.storage.sync()

    def disabled(self, kind: str) -> set[str]:
        raw = self.storage.value(f"disabled_{kind}", "", type=str)
        return set(str(raw).split(",")) - {""}

    def set_enabled(self, kind: str, name: str, enabled: bool) -> None:
        disabled = self.disabled(kind)
        if enabled:
            disabled.discard(name)
        else:
            disabled.add(name)
        self.storage.setValue(f"disabled_{kind}", ",".join(sorted(disabled)))
        self.storage.sync()

    @property
    def auto_sync(self) -> bool:
        return bool(self.storage.value("database_auto_sync", True, type=bool))

    def set_auto_sync(self, enabled: bool) -> None:
        self.storage.setValue("database_auto_sync", enabled)
        self.storage.sync()
