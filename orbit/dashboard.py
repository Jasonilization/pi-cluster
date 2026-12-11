"""LAN ground-station interface. It reads the archive; it does not invent passes."""

from __future__ import annotations

import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from orbit.config import archive_root, load_cluster
from orbit.db import connect, rows

STATIC = Path(__file__).resolve().parent / "static" / "index.html"


def status_payload(satellite: str | None = None, obs_status: str | None = None, kind: str | None = None) -> dict:
    cluster = load_cluster()
    where = []
    args: list[str] = []
    if satellite:
        where.append("name = ?")
        args.append(satellite)
    if obs_status:
        where.append("status = ?")
        args.append(obs_status)
    if kind:
        where.append("kind = ?")
        args.append(kind)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with connect() as con:
        observations = rows(
            con,
            f"SELECT * FROM observations{clause} ORDER BY id DESC LIMIT 100",
            tuple(args),
        )
        passes = rows(con, "SELECT * FROM passes ORDER BY aos LIMIT 50")
        proposals = rows(con, "SELECT * FROM proposals ORDER BY id DESC LIMIT 20")
        nodes = rows(con, "SELECT * FROM nodes ORDER BY name")
        hardware = rows(con, "SELECT * FROM hardware ORDER BY id DESC LIMIT 20")
        metrics = rows(con, "SELECT * FROM metrics ORDER BY id DESC LIMIT 48")
        events = rows(con, "SELECT * FROM events ORDER BY id DESC LIMIT 20")
        lock = (archive_root() / "sdr.lock").is_file()
    for row in observations:
        row["metadata"] = json.loads(row["metadata"] or "{}")
    for row in nodes:
        row["payload"] = json.loads(row["payload"])
    return {
        "station": cluster["station_name"],
        "observer": cluster["observer"],
        "excluded": cluster["excluded"],
        "satellites": cluster["satellites"],
        "sdr_lock_present": lock,
        "passes": passes,
        "observations": observations,
        "proposals": proposals,
        "nodes": nodes,
        "hardware": hardware,
        "metrics": metrics,
        "events": events,
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path in {"/", "/index.html"}:
            body = STATIC.read_bytes()
            self._send(200, "text/html; charset=utf-8", body)
            return
        if parsed.path == "/api/status":
            query = parse_qs(parsed.query)
            payload = status_payload(
                _one(query, "satellite"),
                _one(query, "status"),
                _one(query, "kind"),
            )
            self._send(200, "application/json", json.dumps(payload).encode())
            return
        if parsed.path.startswith("/media/"):
            self._media(parsed.path)
            return
        self._send(404, "text/plain", b"not found")

    def _media(self, path: str) -> None:
        parts = path.split("/")
        if len(parts) != 4 or parts[2] not in {"preview", "image"}:
            self._send(404, "text/plain", b"not found")
            return
        column = "preview_path" if parts[2] == "preview" else "image_path"
        with connect() as con:
            row = con.execute(f"SELECT {column} AS path FROM observations WHERE id=?", (parts[3],)).fetchone()
        if row is None or not row["path"]:
            self._send(404, "text/plain", b"not found")
            return
        file_path = Path(row["path"]).resolve()
        root = archive_root().resolve()
        if root not in file_path.parents or not file_path.is_file():
            self._send(404, "text/plain", b"not found")
            return
        mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        self._send(200, mime, file_path.read_bytes())

    def _send(self, code: int, content_type: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:
        return


def _one(query: dict, key: str) -> str | None:
    values = query.get(key)
    return values[0] if values else None


def serve(host: str, port: int) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"Orbit dashboard http://{host}:{port}")
    httpd.serve_forever()
