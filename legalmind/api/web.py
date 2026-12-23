"""Serves the built web app from the same address as the API, so no other origin needs access."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
HEADERS = {
    # Scripts, styles and connections from this address only.
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(self)",
    "Cache-Control": "no-cache",  # the page names the current scripts, which are cached for good
}
RESERVED = ("api/", "health/", "metrics", "docs", "redoc", "openapi.json", "assets/")


def add_web_app(app: FastAPI, dist: Path = DIST) -> None:
    """Does nothing when the web app was not built, so the API can run alone."""
    index = dist / "index.html"
    if not index.is_file():
        return
    root = dist.resolve()
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> FileResponse:
        if path.startswith(RESERVED):
            raise HTTPException(404, "Not found.")
        file = (root / path).resolve()
        if path and file.is_file() and file.is_relative_to(root):
            return FileResponse(file, headers=HEADERS)
        return FileResponse(index, headers=HEADERS)  # the app shows the page for this address
