"""Serwowanie frontendu z wersjonowanymi adresami zasobów.

Pliki frontendu są dostępne pod /v/<wersja>/..., gdzie wersja to skrót treści
całego katalogu frontend/. index.html jest renderowany z adresami w tym prefiksie,
a wszystkie importy w JS (też dynamiczne import()) są względne, więc przeglądarka
rozwiązuje je w obrębie tego samego prefiksu. Każda zmiana dowolnego pliku daje
nowe adresy, więc po wdrożeniu ani przeglądarka, ani Cloudflare nie mogą
połączyć starych modułów z nowymi.
"""

import hashlib
import re
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

ASSETS_ROOT = "/v/"

# href/src w <link> i <script> z adresem względnym (bez schematu, "/" i "#").
_RELATIVE_ASSET = re.compile(
    r'(<(?:link|script)\b[^>]*?\s(?:href|src)=")(?![a-z][a-z0-9+.-]*:|/|#)([^"]+)"',
    re.IGNORECASE,
)


def asset_version(directory: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        digest.update(path.relative_to(directory).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()[:12]


def render_index(html: str, prefix: str) -> str:
    return _RELATIVE_ASSET.sub(lambda m: f'{m[1]}{prefix}{m[2]}"', html)


def mount_frontend(app: FastAPI, directory: Path, prefix: str) -> None:
    """Rejestruje index.html (z wersjonowanymi adresami) i pliki pod prefiksem.

    Nieznane wersje dają 404 - stara karta nie dostanie nowych plików pod starym adresem.
    """
    index_html = render_index((directory / "index.html").read_text(encoding="utf-8"), prefix)

    async def index(_request: Request) -> HTMLResponse:
        return HTMLResponse(index_html)

    app.add_route("/", index, include_in_schema=False)
    app.add_route("/index.html", index, include_in_schema=False)
    app.mount(prefix.rstrip("/"), StaticFiles(directory=directory), name="frontend-assets")
    # Stare adresy bez wersji (np. karta otwarta przed wdrożeniem) - zawsze rewalidowane.
    app.mount("/", StaticFiles(directory=directory, html=True), name="frontend")
