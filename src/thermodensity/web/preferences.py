"""Per-user JSON preferences shared by the launcher and the web API."""

import json
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from threading import RLock
from typing import Any

from thermodensity.core.files import atomic_output, portable_path, resolve_portable_path

logger = logging.getLogger(__name__)

KINDS = ("models", "sources")


def default_preferences_path() -> Path:
    """Return the per-user preference file, honouring an explicit override."""
    override = os.environ.get("THERMODENSITY_PREFERENCES")
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "ThermoDensity Studio" / "preferences.json"
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "thermodensity-studio" / "preferences.json"


class Preferences:
    def __init__(self, path: Path | None = None, *, base_dir: Path | None = None) -> None:
        self.path = path if path is not None else default_preferences_path()
        self.base_dir = (base_dir or Path.cwd()).resolve()
        self._lock = RLock()
        self._values = self._read()

    @property
    def root_pinned(self) -> bool:
        return bool(os.environ.get("THERMODENSITY_DATA_ROOT"))

    @property
    def data_root(self) -> Path | None:
        value = self._values.get("data_root")
        return (
            resolve_portable_path(value, self.base_dir)
            if isinstance(value, str) and value
            else None
        )

    def set_data_root(self, path: Path) -> None:
        self._update({"data_root": portable_path(path, self.base_dir)})

    def disabled(self, kind: str) -> set[str]:
        if kind not in KINDS:
            raise ValueError(f"Unknown preference kind: {kind}")
        value = self._values.get(f"disabled_{kind}", [])
        if not isinstance(value, list):
            return set()
        return {str(item) for item in value}

    def set_enabled(self, kind: str, name: str, enabled: bool) -> None:
        self.apply_settings({kind: name}, enabled)

    def apply_settings(
        self,
        toggles: dict[str, str],
        enabled: bool,
        auto_sync: bool | None = None,
        order: Sequence[str] | None = None,
    ) -> None:
        """Publish the validated settings in a single file replacement."""
        with self._lock:
            changes: dict[str, Any] = {}
            for kind, name in toggles.items():
                disabled = self.disabled(kind)
                if enabled:
                    disabled.discard(name)
                else:
                    disabled.add(name)
                changes[f"disabled_{kind}"] = sorted(disabled)
            if auto_sync is not None:
                changes["database_auto_sync"] = auto_sync
            if order is not None:
                changes["parameter_order"] = list(order)
            if changes:
                self._update(changes)

    @property
    def auto_sync(self) -> bool:
        value = self._values.get("database_auto_sync", True)
        return value if isinstance(value, bool) else True

    def set_auto_sync(self, enabled: bool) -> None:
        self._update({"database_auto_sync": bool(enabled)})

    @property
    def parameter_order(self) -> tuple[str, ...]:
        """User-chosen order of the environmental preview parameter list."""
        value = self._values.get("parameter_order", [])
        if not isinstance(value, list):
            return ()
        return tuple(str(item) for item in value)

    def set_parameter_order(self, names: Sequence[str]) -> None:
        self._update({"parameter_order": [str(name) for name in names]})

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "data_root": str(self.data_root) if self.data_root else None,
                "disabled_models": sorted(self.disabled("models")),
                "disabled_sources": sorted(self.disabled("sources")),
                "database_auto_sync": self.auto_sync,
                "parameter_order": list(self.parameter_order),
                "root_pinned": self.root_pinned,
                "path": str(self.path),
            }

    def _update(self, changes: dict[str, Any]) -> None:
        with self._lock:
            pending = {**self._values, **changes}
            self._write(pending)
            self._values = pending

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            logger.warning("Ignoring unreadable preferences at %s: %s", self.path, error)
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, pending: dict[str, Any]) -> None:
        payload = json.dumps(pending, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        with atomic_output(self.path, prefix="preferences-") as temporary:
            temporary.write_text(payload, encoding="utf-8")
