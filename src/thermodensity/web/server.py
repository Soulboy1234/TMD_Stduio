"""Loopback HTTP server for the local ThermoDensity Studio console."""

import json
import logging
import math
import mimetypes
import threading
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse
from uuid import UUID

import numpy as np

from thermodensity.core.exceptions import ThermoDensityError
from thermodensity.web import orbit, runtime
from thermodensity.web.input_errors import ApiError, orbit_time_error
from thermodensity.web.state import StudioState

logger = logging.getLogger(__name__)
STATIC_ROOT = Path(__file__).resolve().parent / "static"
MAX_BODY_BYTES = 8 * 1024 * 1024


def json_ready(value: Any) -> Any:
    """Convert scientific payloads into strict JSON without NaN or numpy scalars."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    if isinstance(value, np.ndarray):
        return json_ready(value.tolist())
    if isinstance(value, np.generic):
        return json_ready(value.item())
    if isinstance(value, Mapping):
        return {str(key): json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [json_ready(item) for item in value]
    if isinstance(value, (datetime, UUID, Path)):
        return str(value)
    if is_dataclass(value) and not isinstance(value, type):
        return json_ready(asdict(value))
    return str(value)


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], state: StudioState) -> None:
        self.state = state
        # Serialize mutation admission with root changes. Workers and polling
        # remain independent of this lock.
        self.submission_lock = threading.RLock()
        super().__init__((runtime.console_host(address[0]), address[1]), StudioHandler)


class StudioHandler(BaseHTTPRequestHandler):
    server: StudioServer
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        logger.debug("%s - %s", self.address_string(), format % args)

    # -------------------------------------------------------------- transport

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def _dispatch(self, method: str) -> None:
        if not self._host_allowed():
            self.close_connection = True
            self._send_json({"error": "Host 不被允许"}, HTTPStatus.FORBIDDEN)
            return
        parsed = urlparse(self.path)
        # Empty selection keys must not silently become a legacy unscoped read.
        scoped = parsed.path in {
            "/api/series",
            "/api/section",
            "/api/perturbation/inputs",
            "/api/browse/probe",
        }
        params = parse_qs(parsed.query, keep_blank_values=scoped)
        query = {key: values[0] for key, values in params.items()}
        try:
            payload = self._read_json() if method == "POST" else {}
            expected = self.headers.get("X-Workspace-Id")
            if method == "POST":
                with self.server.submission_lock:
                    self._check_workspace(expected)
                    self._route(method, parsed.path, query, payload)
            else:
                self._check_workspace(expected)
                self._route(method, parsed.path, query, payload)
        except ApiError as error:
            self._send_json(error.payload(), error.status)
        except (ThermoDensityError, ValueError, KeyError, TypeError, OSError) as error:
            if parsed.path.startswith("/api/orbit/") and (feedback := orbit_time_error(error)):
                self._send_json(feedback.payload(), feedback.status)
                return
            logger.warning("Console request failed: %s", error)
            self._send_json({"error": str(error) or type(error).__name__}, HTTPStatus.BAD_REQUEST)
        except Exception as error:
            logger.exception("Console request crashed")
            self._send_json(
                {"error": f"{type(error).__name__}: {error}"},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def _check_workspace(self, expected: str | None) -> None:
        if expected is not None and expected != self.server.state.workspace_id:
            raise ApiError("工作区已切换，请刷新页面后重新选择", HTTPStatus.CONFLICT)

    def _host_allowed(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        port = self.server.server_port
        allowed = {
            f"127.0.0.1:{port}",
            f"localhost:{port}",
            f"[::1]:{port}",
            "127.0.0.1",
            "localhost",
            "[::1]",
        }
        if host not in allowed:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin.lower().startswith(
            (f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}")
        )

    def _read_json(self) -> dict[str, Any]:
        # Unread body bytes must never become the next HTTP/1.1 request.
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError as error:
            self.close_connection = True
            raise ApiError("Content-Length 无效") from error
        if length < 0:
            self.close_connection = True
            raise ApiError("Content-Length 无效")
        if length > MAX_BODY_BYTES:
            self.close_connection = True
            raise ApiError("请求体过大", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        if length == 0:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ApiError(f"JSON 请求体无效：{error}") from error
        if not isinstance(data, dict):
            raise ApiError("JSON 请求体必须是对象")
        return data

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        # A GET admitted before a switch may finish against the new workspace.
        # Recheck only successful reads so the conflict itself can be returned.
        if self.command == "GET" and status == HTTPStatus.OK:
            self._check_workspace(self.headers.get("X-Workspace-Id"))
        body = json.dumps(json_ready(payload), ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, body: bytes, content_type: str, status: int = HTTPStatus.OK) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    # ----------------------------------------------------------------- routes

    def _route(
        self, method: str, path: str, query: dict[str, str], payload: dict[str, Any]
    ) -> None:
        state = self.server.state
        if method == "GET" and path in {"/", "/index.html"}:
            self._serve_static("index.html")
            return
        if method == "GET" and path.startswith("/static/"):
            self._serve_static(path.removeprefix("/static/"))
            return
        if method == "GET" and path == "/favicon.ico":
            self._send_bytes(b"", "image/x-icon", HTTPStatus.NO_CONTENT)
            return

        if path.startswith("/api/orbit/"):
            endpoint = path.removeprefix("/api/orbit/")
            if method == "GET" and endpoint == "download":
                file = state.workspace.orbit.download(query["run_id"], query["export_id"])
                self._check_workspace(self.headers.get("X-Workspace-Id"))
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/zip")
                self.send_header(
                    "Content-Disposition", "attachment; filename*=UTF-8''" + quote(file.name)
                )
                self.send_header("Content-Length", str(file.stat().st_size))
                self.end_headers()
                with file.open("rb") as stream:
                    while chunk := stream.read(1024 * 1024):
                        self.wfile.write(chunk)
            else:
                response = (
                    orbit.get(state, endpoint, query)
                    if method == "GET"
                    else orbit.post(state, endpoint, payload)
                )
                accepted = method == "POST" and endpoint in {
                    "run",
                    "manual-config",
                    "validate",
                    "rerun",
                    "ingest",
                    "science",
                    "compare",
                    "export",
                    "preview",
                    "context",
                    "averages",
                }
                self._send_json(response, HTTPStatus.ACCEPTED if accepted else HTTPStatus.OK)
        elif method == "GET" and path == "/api/bootstrap":
            self._send_json(state.bootstrap())
        elif method == "GET" and path == "/api/job":
            view = state.job_view(query.get("id"))
            self._send_json({"job": view})
        elif method == "GET" and path == "/api/results":
            self._send_json(state.results(query.get("page", "simulation"), query))
        elif method == "GET" and path == "/api/library":
            self._send_json(state.library_payload(query.get("kind", "grid")))
        elif method == "GET" and path == "/api/results/trash":
            state.ensure_idle()
            self._send_json({"results": state.workspace.results.list_trash()})
        elif method == "POST" and path == "/api/results/select":
            self._send_json(state.select_result(payload))
        elif method == "POST" and path == "/api/results/delete":
            self._send_json(state.manage_results(payload))
        elif method == "POST" and path == "/api/results/restore":
            self._send_json(state.manage_results(payload, restore=True))
        elif method == "POST" and path == "/api/results/purge":
            self._send_json(state.start_result_purge(payload), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/results/export":
            self._send_json(state.start_result_download(payload), HTTPStatus.ACCEPTED)
        elif method == "GET" and path == "/api/results/download":
            from thermodensity.services.result_archive import ResultArchiveService

            file = ResultArchiveService(state.settings.data_root).download(query["id"])
            self._check_workspace(self.headers.get("X-Workspace-Id"))
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="simulation-results.zip"')
            self.send_header("Content-Length", str(file.stat().st_size))
            self.end_headers()
            with file.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    self.wfile.write(chunk)
        elif method == "GET" and path == "/api/map":
            self._send_json(state.map_payload(query))
        elif method == "GET" and path == "/api/globe":
            self._send_json(state.globe_payload(query))
        elif method == "GET" and path == "/api/series":
            self._send_json(state.series_payload(query))
        elif method == "GET" and path == "/api/section":
            self._send_json(state.section_payload(query))
        elif method == "GET" and path == "/api/perturbation/inputs":
            self._send_json(state.perturbation_inputs(query))
        elif method == "GET" and path == "/api/overview":
            state.ensure_idle(kind="sync")
            self._send_json(state.overview())
        elif method == "GET" and path == "/api/history":
            state.ensure_idle()
            self._send_json(state.history(query))
        elif method == "GET" and path == "/api/sync/jobs":
            state.ensure_idle()
            self._send_json(state.sync_jobs())
        elif method == "GET" and path == "/api/sync/overview":
            state.ensure_idle(kind="sync")
            self._send_json(state.sync_overview())
        elif method == "GET" and path == "/api/sync/coverage":
            state.ensure_idle(kind="sync")
            self._send_json(state.sync_coverage(query.get("source")))
        elif method == "GET" and path == "/api/browse/probe":
            self._send_json(state.browse_probe(query))
        elif method == "POST" and path == "/api/simulation":
            self._send_json(state.start_simulation(payload), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/perturbation":
            self._send_json(state.start_perturbation(payload), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/manual/import":
            self._send_json(state.manual_files.chunk(payload))
        elif method == "POST" and path == "/api/manual/template":
            self._send_json(state.manual_templates(payload), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/manual/preview":
            self._send_json(
                state.preview_manual(payload),
                HTTPStatus.ACCEPTED if "manual_files" in payload else HTTPStatus.OK,
            )
        elif method == "POST" and path == "/api/job/cancel":
            self._send_json(state.cancel_job(str(payload.get("id", ""))))
        elif method == "POST" and path == "/api/sample":
            self._send_json(state.sample(payload))
        elif method == "POST" and path == "/api/export":
            self._send_json(state.start_export(payload), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/history/details":
            state.ensure_idle()
            self._send_json(state.history_details(payload.get("run_ids")))
        elif method == "POST" and path == "/api/history/open":
            self._send_json(state.start_history_open(payload.get("run_ids")), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/history/rerun":
            self._send_json(state.start_history_rerun(payload.get("run_ids")), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/browse":
            self._send_json(state.start_browse(payload), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/browse/export":
            self._send_json(state.start_browse_export(payload), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/sync":
            self._send_json(state.start_sync(payload), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/sync/batch":
            self._send_json(state.start_sync_batch(payload), HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/sync/windows":
            self._send_json(state.set_windows(payload))
        elif method == "POST" and path == "/api/settings":
            self._send_json(state.update_settings(payload))
        elif method == "POST" and path == "/api/workspace":
            self._send_json(state.set_root(payload))
        elif method == "POST" and path == "/api/shutdown":
            self._send_json({"ok": True})
            logger.info("Console shutdown requested")
            state.shutdown()
        else:
            self._send_json({"error": "接口不存在"}, HTTPStatus.NOT_FOUND)

    def _serve_static(self, name: str) -> None:
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ApiError("非法静态资源路径", HTTPStatus.NOT_FOUND)
        path = STATIC_ROOT / relative
        if not path.is_file():
            raise ApiError("静态资源不存在", HTTPStatus.NOT_FOUND)
        content_type = (
            "application/geo+json"
            if path.suffix == ".geojson"
            else mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        )
        if path.suffix == ".mjs":
            # The module loader requires JavaScript even without an OS MIME mapping.
            content_type = "text/javascript"
        if content_type.startswith("text/") or content_type == "application/javascript":
            content_type += "; charset=utf-8"
        self._send_bytes(path.read_bytes(), content_type)


def create_server(
    state: StudioState, host: str = runtime.CONSOLE_HOST, port: int = 0
) -> StudioServer:
    server = StudioServer((host, port), state)

    def shutdown() -> None:
        threading.Thread(target=server.shutdown, name="thermodensity-shutdown").start()

    state.bind_shutdown(shutdown)
    return server
