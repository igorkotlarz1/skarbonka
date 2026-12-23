"""FastAPI application factory."""

import os
from pathlib import Path

from fastapi import FastAPI

from skarbonka import __version__
from skarbonka.api.categorization import router as categorization_router
from skarbonka.api.dashboard import router as dashboard_router
from skarbonka.api.frontend import serve_frontend
from skarbonka.api.imports import router as imports_router
from skarbonka.api.settlements import router as settlements_router
from skarbonka.api.transactions import router as transactions_router


def create_app(static_dir: Path | None = None) -> FastAPI:
    """Build the API app. Routers are added here as milestones land.

    With `static_dir` (or `SKARBONKA_STATIC_DIR`, set in the Docker image) it also serves the
    built frontend.
    """
    app = FastAPI(title="Skarbonka", version=__version__)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(imports_router)
    app.include_router(categorization_router)
    app.include_router(transactions_router)
    app.include_router(settlements_router)
    app.include_router(dashboard_router)
    static = static_dir or os.environ.get("SKARBONKA_STATIC_DIR")
    if static:
        serve_frontend(app, Path(static))
    return app


app = create_app()
