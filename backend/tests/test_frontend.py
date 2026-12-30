"""Testy statycznego frontendu: zgodność z CSP, kompletność plików, brak niebezpiecznych wzorców.

Logikę JS testują osobno testy Node (tests/frontend/ w katalogu głównym projektu).
Tutaj pilnujemy tego, co mogłoby po cichu zepsuć aplikację w przeglądarce:
politykę CSP (brak inline script/style), brakujące pliki w importach oraz
wstrzykiwanie HTML z danymi (XSS).
"""

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import PROJECT_ROOT, get_settings
from app.frontend import asset_version, render_index

FRONTEND = PROJECT_ROOT / "frontend"
JS_FILES = sorted((FRONTEND / "js").rglob("*.js"))
CSS_FILES = sorted((FRONTEND / "css").rglob("*.css"))

# icons.js zawiera wyłącznie stałe SVG zapisane w kodzie (bez danych użytkownika).
INNER_HTML_WHITELIST = {"icons.js"}


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    handle_startendtag = handle_starttag


def _parse_index() -> _Collector:
    parser = _Collector()
    parser.feed((FRONTEND / "index.html").read_text(encoding="utf-8"))
    return parser


def _rel(path: Path) -> str:
    return str(path.relative_to(FRONTEND))


def test_frontend_files_exist():
    assert (FRONTEND / "index.html").is_file()
    assert JS_FILES, "brak plików JS"
    assert CSS_FILES, "brak plików CSS"


def test_index_is_polish_mobile_friendly_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    parser = _parse_index()
    html = next(attrs for tag, attrs in parser.tags if tag == "html")
    assert html.get("lang") == "pl"
    viewport = [a for t, a in parser.tags if t == "meta" and a.get("name") == "viewport"]
    assert viewport and "width=device-width" in viewport[0]["content"]
    assert any(t == "title" for t, _ in parser.tags)


def test_index_has_no_inline_script_style_or_handlers():
    parser = _parse_index()
    for tag, attrs in parser.tags:
        if tag == "script":
            assert attrs.get("src"), "inline <script> zablokuje CSP (script-src 'self')"
        assert tag != "style", "inline <style> zablokuje CSP (style-src 'self')"
        assert "style" not in attrs, f"atrybut style na <{tag}> zablokuje CSP"
        bad = [name for name in attrs if name.startswith("on")]
        assert not bad, f"inline handler {bad} na <{tag}> zablokuje CSP"


def test_static_files_are_served_with_csp(client):
    prefix = _assets_prefix(client)
    for path in FRONTEND.rglob("*"):
        if not path.is_file() or path.suffix not in {".html", ".js", ".css", ".svg"}:
            continue
        rel = path.relative_to(FRONTEND).as_posix()
        for url in ("/" if rel == "index.html" else f"/{rel}", f"{prefix}{rel}"):
            response = client.get(url)
            assert response.status_code == 200, url
            csp = response.headers.get("content-security-policy", "")
            assert "default-src 'self'" in csp and "script-src 'self'" in csp, url


# ---------- wersjonowanie zasobów i cache ----------

_VERSIONED = re.compile(r"^/v/[0-9a-f]{12}/")


def _index_assets(html: str) -> list[str]:
    parser = _Collector()
    parser.feed(html)
    return [
        attrs["src"] if tag == "script" else attrs["href"]
        for tag, attrs in parser.tags
        if (tag == "script" and attrs.get("src")) or (tag == "link" and attrs.get("href"))
    ]


def _assets_prefix(client) -> str:
    assets = _index_assets(client.get("/").text)
    return _VERSIONED.match(assets[0])[0]


def test_index_references_only_versioned_assets(client):
    for url in ("/", "/index.html"):
        response = client.get(url)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-cache"
        assets = _index_assets(response.text)
        assert len(assets) >= 5  # favicon, 3 x CSS, app.js
        prefixes = {_VERSIONED.match(asset)[0] for asset in assets if _VERSIONED.match(asset)}
        assert len(prefixes) == 1 and len(assets) == sum(1 for a in assets if _VERSIONED.match(a)), assets
        for asset in assets:
            assert client.get(asset).status_code == 200, asset


def test_versioned_assets_are_revalidated_outside_production(client):
    response = client.get(f"{_assets_prefix(client)}js/format.js")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-cache"


def test_versioned_assets_are_immutable_in_production(make_app, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_env", "production")
    with TestClient(make_app()) as client:
        prefix = _assets_prefix(client)
        assert client.get("/").headers["cache-control"] == "private, no-cache"
        for rel in ("js/app.js", "js/views/recipe-form.js", "css/base.css", "favicon.svg"):
            response = client.get(f"{prefix}{rel}")
            assert response.status_code == 200, rel
            assert response.headers["cache-control"] == "public, max-age=31536000, immutable", rel
            again = client.get(f"{prefix}{rel}", headers={"If-None-Match": response.headers["etag"]})
            assert again.status_code == 304
            assert again.headers["cache-control"] == "public, max-age=31536000, immutable"
        # Stara (nieznana) wersja: 404 bez zapisu w cache, a nie nowe pliki pod starym adresem.
        stale = client.get("/v/000000000000/js/format.js")
        assert stale.status_code == 404
        assert stale.headers["cache-control"] == "no-store"
        # Adresy bez wersji (karta sprzed wdrożenia) nadal działają, ale są zawsze rewalidowane.
        legacy = client.get("/js/format.js")
        assert legacy.status_code == 200
        assert legacy.headers["cache-control"] == "private, no-cache"
        assert client.get("/api/auth/me").headers["cache-control"] == "no-store"


def test_unversioned_files_must_be_revalidated(client):
    first = client.get("/js/format.js")
    assert first.headers["cache-control"] == "private, no-cache"

    again = client.get("/js/format.js", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304
    assert again.headers["cache-control"] == "private, no-cache"


def test_asset_version_changes_with_any_file(tmp_path):
    (tmp_path / "js" / "views").mkdir(parents=True)
    (tmp_path / "index.html").write_text("<html></html>")
    view = tmp_path / "js" / "views" / "a.js"
    view.write_text("export const a = 1;")
    first = asset_version(tmp_path)
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert asset_version(tmp_path) == first
    view.write_text("export const a = 2;")
    assert asset_version(tmp_path) != first
    view.write_text("export const a = 1;")
    (tmp_path / "js" / "b.js").write_text("")
    assert asset_version(tmp_path) != first


def test_render_index_rewrites_only_relative_assets():
    html = (
        '<link rel="icon" href="favicon.svg"><link rel="stylesheet" href="css/a.css">'
        '<a href="#/x">x</a><link href="/abs.css"><link href="https://example.org/x.css">'
        '<script type="module" src="js/app.js"></script>'
    )
    out = render_index(html, "/v/abc/")
    assert '<link rel="icon" href="/v/abc/favicon.svg">' in out
    assert 'href="/v/abc/css/a.css"' in out
    assert 'src="/v/abc/js/app.js"' in out
    assert 'href="#/x"' in out and 'href="/abs.css"' in out and 'href="https://example.org/x.css"' in out


def test_index_references_resolve():
    for tag, attrs in _parse_index().tags:
        target = attrs.get("src") if tag == "script" else attrs.get("href") if tag == "link" else None
        if not target or target.startswith(("#", "data:")):
            continue
        assert not re.match(r"^(https?:)?//", target), f"zewnętrzny zasób {target} zablokuje CSP"
        assert (FRONTEND / target.lstrip("/")).is_file(), f"brak pliku {target}"


_IMPORT = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+)['"](\.{1,2}/[^'"]+)['"]""")


@pytest.mark.parametrize("path", JS_FILES, ids=_rel)
def test_relative_imports_resolve(path):
    for target in _IMPORT.findall(path.read_text(encoding="utf-8")):
        assert (path.parent / target).resolve().is_file(), f"{_rel(path)}: brak pliku {target}"


_ANY_IMPORT = re.compile(r"""(?:\bfrom\s+|\bimport\s*\(\s*|^\s*import\s+)['"`]([^'"`]+)['"`]""", re.MULTILINE)


@pytest.mark.parametrize("path", JS_FILES, ids=_rel)
def test_imports_stay_inside_versioned_prefix(path):
    """Tylko importy względne dziedziczą prefiks /v/<wersja>/ modułu, który je wykonuje."""
    text = re.sub(r"/\*.*?\*/|^\s*//.*$", "", path.read_text(encoding="utf-8"), flags=re.DOTALL | re.MULTILINE)
    for target in _ANY_IMPORT.findall(text):
        assert target.startswith(("./", "../")), f"{_rel(path)}: import {target!r} ominie wersjonowanie"
    assert not re.search(r"\bimport\s*\(\s*[^'\"`\s]", text), f"{_rel(path)}: dynamiczny import ze zmiennej"


@pytest.mark.parametrize("path", CSS_FILES, ids=_rel)
def test_css_has_no_absolute_urls(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"""url\(\s*['"]?/|@import\s+['"]?/""", text), f"{_rel(path)}: adres absolutny"


def test_no_external_urls():
    allowed = ("http://www.w3.org/",)  # przestrzeń nazw SVG - nie jest żądaniem sieciowym
    for path in [*JS_FILES, *CSS_FILES, FRONTEND / "index.html"]:
        text = path.read_text(encoding="utf-8")
        for url in re.findall(r"https?://[^\s'\")]+", text):
            assert url.startswith(allowed), f"{_rel(path)}: zewnętrzny adres {url}"


@pytest.mark.parametrize("path", JS_FILES, ids=_rel)
def test_js_does_not_inject_html_or_eval(path):
    text = path.read_text(encoding="utf-8")
    if path.name not in INNER_HTML_WHITELIST:
        assert not re.search(r"\.(innerHTML|outerHTML)\b|insertAdjacentHTML|document\.write", text), (
            f"{_rel(path)}: wstrzykiwanie HTML (ryzyko XSS) - użyj h() / textContent"
        )
    assert not re.search(r"\beval\s*\(|new\s+Function\s*\(", text), f"{_rel(path)}: eval / new Function"


@pytest.mark.parametrize("path", JS_FILES, ids=_rel)
def test_js_does_not_set_style_attribute(path):
    """Atrybut style jest blokowany przez CSP; CSSOM (el.style.x = ...) jest dozwolony."""
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"""setAttribute\(\s*['"]style['"]""", text), _rel(path)
    assert not re.search(r"""(?<![.\w])style\s*:\s*['"`]""", text), f"{_rel(path)}: właściwość style w h()"
    assert not re.search(r"""cssText|\.setProperty\(\s*['"]style""", text), _rel(path)


def test_views_declared_in_router_exist():
    app_js = (FRONTEND / "js" / "app.js").read_text(encoding="utf-8")
    views = re.findall(r"import\('\./(views/[\w-]+\.js)'\)", app_js)
    assert len(views) >= 8
    for view in views:
        source = (FRONTEND / "js" / view).read_text(encoding="utf-8")
        assert re.search(r"export\s+async\s+function\s+mount\s*\(", source), f"{view}: brak mount(ctx)"
