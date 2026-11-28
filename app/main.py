"""App entry point.

Run locally:  .venv\\Scripts\\uvicorn app.main:app --reload
Then open http://127.0.0.1:8000
"""

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.config import ConfigError
from app.db.repository import DatabaseError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(
    title="Multi-Agent SEO Content Engine",
    description="Researcher -> Outliner -> Writer -> Critic pipeline with a self-correction loop.",
    version="1.0.0",
)
app.include_router(router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.exception_handler(DatabaseError)
def database_error_handler(_: Request, error: DatabaseError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(error)})


@app.exception_handler(ConfigError)
def config_error_handler(_: Request, error: ConfigError) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": str(error)})


@app.get("/", include_in_schema=False)
def studio() -> FileResponse:
    """The Editorial Studio dashboard (a single-page app)."""
    return FileResponse(STATIC_DIR / "index.html")
