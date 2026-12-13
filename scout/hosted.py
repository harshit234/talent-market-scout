"""Single-reviewer entry point behind Render's HTTPS proxy."""

import base64
import binascii
import os
import re
import secrets
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request, Response
from starlette.middleware.base import RequestResponseEndpoint

from .live import settings
from .web import create_app


def hosted_app(host: str, password: str, root: Path = Path(".scout/web")) -> FastAPI:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.onrender\.com", host):
        raise ValueError("Expected the assigned Render hostname.")
    if not password.isascii() or not password.isprintable() or len(password.strip()) < 20:
        raise ValueError("Set SCOUT_PASSWORD to at least 20 printable ASCII characters.")
    expected = f"scout:{password}".encode()
    app = create_app(root, public_host=host)

    @app.middleware("http")
    async def gate(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path == "/healthz" and request.method in {"GET", "HEAD"}:
            return Response("ok", media_type="text/plain")
        if request.headers.get("host") != host:
            return Response(status_code=400)
        # Only the Render TLS gateway should expose this process to the internet.
        if request.headers.get("x-forwarded-proto", request.url.scheme) != "https":
            return Response(status_code=403)
        scheme, _, value = request.headers.get("authorization", "").partition(" ")
        try:
            supplied = base64.b64decode(value, validate=True)
        except (ValueError, binascii.Error):
            supplied = b""
        if scheme.lower() != "basic" or not secrets.compare_digest(expected, supplied):
            return Response(
                status_code=401,
                headers={
                    "WWW-Authenticate": 'Basic realm="Talent Market Scout"',
                    "Cache-Control": "no-store",
                },
            )
        if request.method == "POST" and request.headers.get("origin") != f"https://{host}":
            return Response(status_code=403)
        request.scope["scheme"] = "https"
        return await call_next(request)

    return app


if __name__ == "__main__":
    settings()
    uvicorn.run(
        hosted_app(os.environ["RENDER_EXTERNAL_HOSTNAME"], os.environ["SCOUT_PASSWORD"]),
        host="0.0.0.0",
        port=int(os.environ["PORT"]),
        access_log=False,
        proxy_headers=False,
    )
