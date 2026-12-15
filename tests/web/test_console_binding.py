"""Local console contract. Simulate every bind and avoid external lookups."""

import argparse
from http.server import ThreadingHTTPServer
from unittest.mock import Mock, call

import pytest

from thermodensity.app import lifecycle, main
from thermodensity.web import server


@pytest.mark.parametrize("mode", [[], ["--start"]])
@pytest.mark.parametrize("host", ["", "0.0.0.0", "127.0.0.2", "::1", "example.invalid"])
def test_invalid_host_rejected_before_preferences(mode, host, monkeypatch, capsys):
    monkeypatch.setattr(main, "Preferences", lambda: pytest.fail("preferences accessed"))
    with pytest.raises(SystemExit) as error:
        main.main([*mode, "--host", host, "--no-browser"])
    assert error.value.code == 2
    assert "127.0.0.1" in capsys.readouterr().err


def test_background_checks_before_reuse_and_normalizes_child(monkeypatch):
    monkeypatch.setattr(lifecycle, "_reuse", lambda: pytest.fail("tried to reuse"))
    args = argparse.Namespace(host="example.invalid", port=0, data_root=None)
    with pytest.raises(ValueError, match="127.0.0.1"):
        lifecycle.start(args, Mock(), open_browser=False)
    args.host = "localhost"
    command = lifecycle._child_command(args)
    assert command[command.index("--host") + 1] == "127.0.0.1"


@pytest.mark.parametrize("factory", [True, False])
def test_bind_contract_even_without_launcher(factory, monkeypatch):
    bound = Mock(return_value=None)
    monkeypatch.setattr(ThreadingHTTPServer, "__init__", bound)
    state = Mock()

    def make(host):
        if factory:
            return server.create_server(state, host)
        return server.StudioServer((host, 0), state)

    with pytest.raises(ValueError, match="127.0.0.1"):
        make("example.invalid")
    bound.assert_not_called()
    state.bind_shutdown.assert_not_called()
    make("LOCALHOST")
    bound.assert_called_once_with(("127.0.0.1", 0), server.StudioHandler)


def test_default_port_fallback_never_changes_address(monkeypatch):
    state = Mock()
    bind = Mock(side_effect=[OSError("busy"), None, OSError("busy")])
    monkeypatch.setattr(ThreadingHTTPServer, "__init__", bind)
    main._bind(state, "localhost", main.DEFAULT_PORT)
    assert bind.call_args_list == [
        call(("127.0.0.1", port), server.StudioHandler) for port in (main.DEFAULT_PORT, 0)
    ]
    with pytest.raises(OSError, match="busy"):
        main._bind(state, "127.0.0.1", 1234)
    assert bind.call_count == 3
