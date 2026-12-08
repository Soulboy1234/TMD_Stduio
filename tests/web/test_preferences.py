import json
from pathlib import Path

import pytest

from thermodensity.web.preferences import Preferences, default_preferences_path


def test_preferences_persist_and_tolerate_corruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("THERMODENSITY_DATA_ROOT", raising=False)
    path = tmp_path / "preferences.json"
    preferences = Preferences(path)
    assert preferences.data_root is None
    assert preferences.disabled("models") == set()
    assert preferences.auto_sync is True
    assert preferences.root_pinned is False

    preferences.set_data_root(tmp_path / "data")
    preferences.set_enabled("models", "nrlmsis21", False)
    preferences.set_enabled("sources", "gfz", False)
    preferences.set_enabled("models", "jb2008", False)
    preferences.set_enabled("models", "jb2008", True)
    preferences.set_auto_sync(False)
    preferences.set_parameter_order(["Dst", "Kp", "AE"])

    reloaded = Preferences(path)
    assert reloaded.data_root == tmp_path / "data"
    assert reloaded.disabled("models") == {"nrlmsis21"}
    assert reloaded.disabled("sources") == {"gfz"}
    assert reloaded.auto_sync is False
    assert reloaded.parameter_order == ("Dst", "Kp", "AE")
    assert json.loads(path.read_text())["disabled_models"] == ["nrlmsis21"]
    assert json.loads(path.read_text())["parameter_order"] == ["Dst", "Kp", "AE"]
    assert json.loads(path.read_text())["data_root"] == "data"

    path.write_text("{not json", encoding="utf-8")
    broken = Preferences(path)
    assert broken.data_root is None
    assert broken.auto_sync is True

    with pytest.raises(ValueError):
        preferences.disabled("unknown")


def test_preferences_keep_external_data_roots_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    external = tmp_path / "external-data"
    monkeypatch.chdir(workspace)
    path = tmp_path / "preferences.json"

    Preferences(path).set_data_root(external)

    assert json.loads(path.read_text())["data_root"] == str(external.resolve())
    assert Preferences(path).data_root == external.resolve()


def test_default_path_honours_environment_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("THERMODENSITY_PREFERENCES", str(tmp_path / "custom.json"))
    assert default_preferences_path() == (tmp_path / "custom.json").resolve()

    monkeypatch.delenv("THERMODENSITY_PREFERENCES")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    assert (
        default_preferences_path()
        == tmp_path / "config" / "thermodensity-studio" / "preferences.json"
    )
