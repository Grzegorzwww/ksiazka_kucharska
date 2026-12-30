"""Bezpieczne przetwarzanie zdjęć potraw.

- rzeczywisty format rozpoznawany z zawartości pliku (Pillow), nie z rozszerzenia ani Content-Type,
- dozwolone: JPEG, PNG, WebP; limit rozmiaru pliku i liczby pikseli (ochrona przed "decompression bomb"),
- obraz jest dekodowany i zapisywany od nowa jako WebP: usuwa to metadane (EXIF/GPS)
  i ewentualną "doklejoną" zawartość,
- nazwa pliku to losowy UUID - nazwa od użytkownika nigdy nie trafia na dysk.
"""

import os
import re
import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import get_settings
from app.errors import InvalidDataError, PayloadTooLargeError, UnsupportedMediaError

ALLOWED_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})
MAX_PIXELS = 40_000_000
MAX_SIDE = 1600
WEBP_QUALITY = 82
_FILENAME_RE = re.compile(r"[0-9a-f]{32}\.webp")


def is_valid_filename(filename: str) -> bool:
    return bool(_FILENAME_RE.fullmatch(filename))


def image_file_path(filename: str) -> Path | None:
    """Ścieżka do istniejącego zdjęcia albo None (nazwa spoza wzorca = brak pliku)."""
    if not is_valid_filename(filename):
        return None
    path = get_settings().recipe_images_path / filename
    return path if path.is_file() else None


def _decode(data: bytes) -> Image.Image:
    try:
        image = Image.open(BytesIO(data))
        if image.format not in ALLOWED_FORMATS:
            raise UnsupportedMediaError("Dozwolone formaty zdjęć: JPEG, PNG, WebP.", field="file")
        if image.width * image.height > MAX_PIXELS:
            raise InvalidDataError("Zdjęcie ma zbyt dużą rozdzielczość.", field="file")
        image.load()
        return image
    except (UnsupportedMediaError, InvalidDataError):
        raise
    except UnidentifiedImageError:
        raise UnsupportedMediaError(
            "Plik nie jest obsługiwanym zdjęciem (JPEG, PNG, WebP).", field="file"
        ) from None
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError, EOFError):
        raise InvalidDataError("Plik zdjęcia jest uszkodzony.", field="file") from None


def _encode(image: Image.Image) -> bytes:
    try:
        image = ImageOps.exif_transpose(image)  # obrót zgodnie z orientacją z aparatu
        has_alpha = image.mode in ("RGBA", "LA") or (
            image.mode == "P" and "transparency" in image.info
        )
        image = image.convert("RGBA" if has_alpha else "RGB")
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        image.info.clear()  # bez EXIF, ICC, XMP
        buffer = BytesIO()
        image.save(buffer, format="WEBP", quality=WEBP_QUALITY, method=4)
        return buffer.getvalue()
    except (OSError, ValueError):
        raise InvalidDataError("Nie udało się przetworzyć zdjęcia.", field="file") from None


def save_recipe_image(data: bytes) -> str:
    """Waliduje, przetwarza i zapisuje zdjęcie. Zwraca nazwę pliku."""
    settings = get_settings()
    if not data:
        raise InvalidDataError("Plik jest pusty.", field="file")
    if len(data) > settings.max_upload_bytes:
        raise PayloadTooLargeError(
            f"Zdjęcie jest za duże (maks. {settings.max_upload_mb} MB).", field="file"
        )
    encoded = _encode(_decode(data))

    directory = settings.recipe_images_path
    directory.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.webp"
    temp_path = directory / f".{filename}.tmp"
    temp_path.write_bytes(encoded)
    os.replace(temp_path, directory / filename)  # atomowo - brak "połówek" plików
    return filename


def delete_recipe_image(filename: str | None) -> None:
    if filename and is_valid_filename(filename):
        (get_settings().recipe_images_path / filename).unlink(missing_ok=True)
