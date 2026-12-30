"""Zdjęcia potraw - dostępne wyłącznie po zalogowaniu."""

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from app.auth.dependencies import require_auth
from app.errors import NotFoundError
from app.services.images import image_file_path

router = APIRouter(prefix="/media", tags=["media"], dependencies=[Depends(require_auth)])


@router.get("/recipes/{filename}")
def recipe_image(filename: str) -> FileResponse:
    path = image_file_path(filename)  # tylko nazwy <uuid>.webp - brak path traversal
    if path is None:
        raise NotFoundError("Nie znaleziono zdjęcia.")
    return FileResponse(
        path,
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )
