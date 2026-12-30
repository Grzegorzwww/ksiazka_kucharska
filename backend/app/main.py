"""Punkt wejścia aplikacji: uvicorn app.main:app --host 127.0.0.1 --port 8000"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import PROJECT_ROOT, get_settings
from app.errors import register_error_handlers
from app.frontend import ASSETS_ROOT, asset_version, mount_frontend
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
    has_frontend = FRONTEND_DIR.is_dir()
    assets_prefix = f"{ASSETS_ROOT}{asset_version(FRONTEND_DIR)}/" if has_frontend else None

    register_error_handlers(app)
    app.add_middleware(BodySizeLimitMiddleware)
    app.add_middleware(
        SecurityHeadersMiddleware, production=settings.is_production, assets_prefix=assets_prefix
    )

    for module in (auth, recipes, categories, ingredients, media):
        app.include_router(module.router)

    # Frontend - statyczne pliki z tego samego adresu co API.
    if has_frontend:
        mount_frontend(app, FRONTEND_DIR, assets_prefix)
    return app


app = create_app()
