"""Punkt wejścia aplikacji: uvicorn app.main:app --host 127.0.0.1 --port 8000"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import PROJECT_ROOT, get_settings
from app.errors import register_error_handlers
from app.middleware import BodySizeLimitMiddleware, SecurityHeadersMiddleware
from app.routers import auth, categories, ingredients, media, recipes

FRONTEND_DIR = PROJECT_ROOT / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_settings().recipe_images_path.mkdir(parents=True, exist_ok=True)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    docs_enabled = not settings.is_production
    app = FastAPI(
        title="Książka Kucharska",
        lifespan=lifespan,
        docs_url="/api/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
    )
    register_error_handlers(app)
    app.add_middleware(BodySizeLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, production=settings.is_production)

    for module in (auth, recipes, categories, ingredients, media):
        app.include_router(module.router)

    # Frontend (etap 4) - statyczne pliki z tego samego adresu co API.
    if FRONTEND_DIR.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app()
