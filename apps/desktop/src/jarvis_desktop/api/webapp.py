"""Serves the JARVIS app to browsers (iPhone, tablet, Mac, Linux, any PC).

The files are built from apps/mobile (``npm run build:web``) and hold no data:
like the phone app, the page can do nothing before it is paired. Only files
found at start-up are served, looked up by exact name, so a request can never
reach another file on this PC.
"""

from __future__ import annotations

import mimetypes
import re
from pathlib import Path

from starlette.responses import FileResponse, Response

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

# The screens in apps/mobile/app; all of them are drawn by index.html.
SCREENS = frozenset({"/", "/pair", "/home", "/screen", "/history", "/settings"})
_TASK_SCREEN = re.compile(r"/task/[0-9a-f-]{1,40}")

# Windows takes these from the registry, where other programs may have changed them.
_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".ttf": "font/ttf",
    ".wasm": "application/wasm",
}


def _policy(host: str) -> str:
    """Only this PC's own files may run or be contacted. 'self' does not include
    WebSockets in older Safari versions, so they are named. ``host`` was checked."""
    return "; ".join(
        (
            "default-src 'none'",
            "script-src 'self' 'wasm-unsafe-eval'",  # the QR reader is WebAssembly, no eval()
            "style-src 'self' 'unsafe-inline'",  # react-native-web writes style elements
            "img-src 'self' data: blob:",
            "font-src 'self' data:",
            "media-src 'self' data: blob:",
            # The two AI services: only with an AI key that the user put into that browser.
            f"connect-src 'self' blob: wss://{host} ws://{host}"
            " https://generativelanguage.googleapis.com https://openrouter.ai",
            "manifest-src 'self'",
            "base-uri 'none'",
            "form-action 'none'",
            "frame-ancestors 'none'",
        )
    )


class WebApp:
    def __init__(self, root: Path = WEB_DIR) -> None:
        self._files = (
            {f"/{p.relative_to(root).as_posix()}": p for p in root.rglob("*") if p.is_file()}
            if (root / "index.html").is_file()
            else {}
        )

    @property
    def available(self) -> bool:
        return bool(self._files)

    def handles(self, method: str, path: str) -> bool:
        return method in ("GET", "HEAD") and self._find(path) is not None

    def _find(self, path: str) -> Path | None:
        if path in SCREENS or _TASK_SCREEN.fullmatch(path):
            path = "/index.html"
        return self._files.get(path)

    def respond(self, path: str, host: str) -> Response:
        file = self._find(path)
        if file is None:
            return Response("not found", status_code=404, media_type="text/plain")
        kind = _TYPES.get(file.suffix) or mimetypes.guess_type(file.name)[0]
        # File names under _expo and assets change with their content.
        fixed = path.startswith(("/_expo/", "/assets/"))
        return FileResponse(
            file,
            media_type=kind or "application/octet-stream",
            headers={
                "Cache-Control": "public, max-age=31536000, immutable" if fixed else "no-cache",
                "Content-Security-Policy": _policy(host),
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "microphone=(self), camera=(self), geolocation=()",
            },
        )
