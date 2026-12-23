"""Serve the built frontend from the API process, so one container is the whole app."""

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse


def serve_frontend(app: FastAPI, static_dir: Path) -> None:
    """A last-resort route: files from `static_dir`, and the page for any app route.

    Register it after every API router, which keep precedence.
    """
    root = static_dir.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str, request: Request) -> FileResponse:
        # A NUL byte (%00) is no file name; resolving it would raise.
        file = (root / path).resolve() if "\0" not in path else root
        if file.is_relative_to(root) and file.is_file():
            return FileResponse(file)
        # A browser navigating to /pulpit wants the page; a script calling a wrong API path
        # wants a 404.
        if "text/html" in request.headers.get("accept", ""):
            return FileResponse(root / "index.html")
        raise HTTPException(status_code=404, detail="Not Found")
