import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from livekit import api

PROJECT_ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
DOTENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(DOTENV_PATH, override=False)


class LiveKitFrontendHandler(BaseHTTPRequestHandler):
    def _send_json(self, status_code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            self._send_json(200, {"status": "ok"})
            return

        if path == "/api/config":
            self._send_json(200, {"wsUrl": os.getenv("LIVEKIT_URL", "")})
            return

        if path.startswith("/api/token"):
            params = parse_qs(parsed.query)
            room = params.get("room", ["friday"])[0]
            identity = params.get("identity", ["ui-user"])[0]
            try:
                token = self._generate_token(room=room, identity=identity)
                self._send_json(200, {"token": token})
                return
            except Exception as exc:  # pragma: no cover - runtime branch
                self._send_json(500, {"error": str(exc)})
                return

        if path in {"/", "/index.html"}:
            file_path = FRONTEND_DIR / "index.html"
            if file_path.exists():
                body = file_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

        # Fall back to static files under frontend/
        requested = (FRONTEND_DIR / path.lstrip("/")).resolve()
        if requested.exists() and FRONTEND_DIR in requested.parents:
            body = requested.read_bytes()
            self.send_response(200)
            if requested.suffix == ".html":
                self.send_header("Content-Type", "text/html; charset=utf-8")
            elif requested.suffix == ".js":
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
            else:
                self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self._send_json(404, {"error": "not found"})

    def log_message(self, format, *args):
        sys.stdout.write(f"[frontend] {format % args}\n")

    def _generate_token(self, room: str, identity: str) -> str:
        api_key = os.getenv("LIVEKIT_API_KEY")
        api_secret = os.getenv("LIVEKIT_API_SECRET")
        if not api_key or not api_secret:
            raise RuntimeError("LIVEKIT_API_KEY and LIVEKIT_API_SECRET must be set in .env")

        token = (
            api.AccessToken(api_key, api_secret)
            .with_identity(identity)
            .with_name(identity)
            .with_grants(
                api.VideoGrants(
                    room_join=True,
                    room=room,
                    can_publish=True,
                    can_subscribe=True,
                    can_publish_data=True,
                )
            )
            .to_jwt()
        )
        return token


def main() -> None:
    host = os.getenv("FRONTEND_HOST", "127.0.0.1")
    port = int(os.getenv("FRONTEND_PORT", "8000"))
    server = ThreadingHTTPServer((host, port), LiveKitFrontendHandler)
    print(f"FRIDAY frontend server running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
