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

from app.config import PROJECT_ROOT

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
    for path in FRONTEND.rglob("*"):
        if not path.is_file() or path.suffix not in {".html", ".js", ".css", ".svg"}:
            continue
        url = "/" if path.name == "index.html" and path.parent == FRONTEND else f"/{path.relative_to(FRONTEND)}"
        response = client.get(url)
        assert response.status_code == 200, url
        csp = response.headers.get("content-security-policy", "")
        assert "default-src 'self'" in csp and "script-src 'self'" in csp, url


def test_static_files_must_be_revalidated(client):
    first = client.get("/js/format.js")
    assert first.headers["cache-control"] == "private, no-cache"

    again = client.get("/js/format.js", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304
    assert again.headers["cache-control"] == "private, no-cache"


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
