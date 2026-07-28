from __future__ import annotations

import argparse
import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .data import export_bootstrap, get_source_overview, get_summary, get_zone_detail, search_zones


STATIC_DIR = Path(__file__).resolve().parent / "static"


class ResearchHandler(BaseHTTPRequestHandler):
    server_version = "TZHistResearch/0.1"

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            self._send_json({"ok": True})
            return
        if path == "/api/bootstrap":
            self._send_json(json.loads(export_bootstrap()))
            return
        if path == "/api/summary":
            self._send_json(get_summary())
            return
        if path == "/api/zones":
            params = parse_qs(parsed.query)
            self._send_json(
                search_zones(
                    query=params.get("q", [""])[0],
                    source=params.get("source", [""])[0],
                    limit=int(params.get("limit", ["50"])[0]),
                )
            )
            return
        if path.startswith("/api/zones/"):
            zone_name = unquote(path.removeprefix("/api/zones/"))
            detail = get_zone_detail(zone_name)
            if detail is None:
                self._send_json({"error": "zone not found"}, status=HTTPStatus.NOT_FOUND)
            else:
                self._send_json(detail)
            return
        if path == "/api/sources":
            self._send_json(get_source_overview())
            return

        if path == "/":
            path = "/index.html"

        file_path = (STATIC_DIR / path.lstrip("/")).resolve()
        if not str(file_path).startswith(str(STATIC_DIR)) or not file_path.exists():
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        content_type = self._content_type(file_path.suffix)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.end_headers()
        self.wfile.write(file_path.read_bytes())

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def _send_json(self, payload: dict | list, status: HTTPStatus = HTTPStatus.OK) -> None:
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    @staticmethod
    def _content_type(suffix: str) -> str:
        return {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".json": "application/json; charset=utf-8",
        }.get(suffix, "application/octet-stream")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the tzhist research platform")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), ResearchHandler)
    print(f"Research platform running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
