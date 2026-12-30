"""Import przepisu ze strony i zdjęcie z linku - parser JSON-LD oraz ochrona przed SSRF."""

import json
import socket

import httpx
import pytest

from app.errors import InvalidDataError
from app.services import recipe_import, web_fetch
from tests.helpers import create_recipe, make_image_bytes

PUBLIC_IP = "93.184.216.34"


def _page(*blocks: object, head: str = "") -> str:
    scripts = "".join(
        f'<script type="application/ld+json">{json.dumps(block)}</script>' for block in blocks
    )
    return f"<html><head><title>Strona</title>{head}{scripts}</head><body>x</body></html>"


RECIPE = {
    "@context": "https://schema.org",
    "@type": "Recipe",
    "name": "Szarlotka &amp; kruszonka",
    "description": "<p>Najlepsza   szarlotka.</p>",
    "image": [{"@type": "ImageObject", "url": "/img/szarlotka.jpg"}],
    "recipeYield": ["8", "8 porcji"],
    "prepTime": "PT30M",
    "cookTime": "PT1H",
    "recipeIngredient": ["500 g mąki", "1 kg jabłek", "  ", "1/2 łyżeczki cynamonu"],
    "recipeInstructions": [
        {
            "@type": "HowToSection",
            "name": "Ciasto",
            "itemListElement": [
                {"@type": "HowToStep", "text": "1. Zagnieć ciasto."},
                {"@type": "HowToStep", "text": "Schłodź <b>1 godzinę</b>."},
            ],
        },
        {"@type": "HowToStep", "text": "Piecz 50 minut."},
    ],
}


# ---------- parser ----------

def test_parse_full_recipe():
    recipe = recipe_import.parse_recipe_page(_page(RECIPE), "https://przepisy.example/szarlotka")
    assert recipe.title == "Szarlotka & kruszonka"
    assert recipe.description == "Najlepsza szarlotka."
    assert recipe.ingredients == ["500 g mąki", "1 kg jabłek", "1/2 łyżeczki cynamonu"]
    assert recipe.steps == ["Zagnieć ciasto.", "Schłodź 1 godzinę.", "Piecz 50 minut."]
    assert recipe.servings == 8
    assert recipe.preparation_time == 90
    assert recipe.image_url == "https://przepisy.example/img/szarlotka.jpg"
    assert recipe.source_url == "https://przepisy.example/szarlotka"


def test_parse_recipe_inside_graph_with_type_list():
    page = _page(
        {"@type": "WebSite", "name": "Blog"},
        {
            "@context": "https://schema.org",
            "@graph": [
                {"@type": "WebPage"},
                {
                    "@type": ["Recipe", "NewsArticle"],
                    "name": "Pierogi",
                    "totalTime": "P0DT2H15M",
                    "recipeYield": "dla 4 osób",
                    "recipeInstructions": "Zrób ciasto.<br>Ulep pierogi.\nGotuj.",
                    "image": "https://cdn.example/p.jpg",
                },
            ],
        },
    )
    recipe = recipe_import.parse_recipe_page(page, "https://blog.example/pierogi")
    assert recipe.title == "Pierogi"
    assert recipe.steps == ["Zrób ciasto.", "Ulep pierogi.", "Gotuj."]
    assert recipe.preparation_time == 135
    assert recipe.servings == 4
    assert recipe.ingredients == []


def test_parse_ignores_broken_json_and_uses_meta_fallbacks():
    page = (
        '<html><head><meta property="og:image" content="https://cdn.example/og.jpg">'
        '<script type="application/ld+json">{zepsuty</script>'
        + _page({"@type": "Recipe", "recipeIngredient": ["Sól"]})[6:]
    )
    recipe = recipe_import.parse_recipe_page(page, "https://blog.example/x")
    assert recipe.title == "Strona"
    assert recipe.image_url == "https://cdn.example/og.jpg"
    assert recipe.ingredients == ["Sól"]


def test_parse_sections_when_no_structured_data():
    """Strona bez JSON-LD: sekcje "Składniki" i "Przygotowanie" (nagłówki h3)."""
    page = """
    <html><head><meta property="og:image" content="/foto.jpg"></head><body>
    <nav><ul><li>Składniki</li><li>Przepisy</li></ul></nav>
    <h1>Puszyste naleśniki</h1>
    <h3>Składniki</h3>
      <div>Ciasto</div>
      <ul><li> 2 szklanki mąki </li><li>3 jajka</li></ul>
      <h4>Nadzienie</h4>
      <ul><li>400 g twarogu</li></ul>
    <h3>Przygotowanie</h3>
      <ul><li>Zmiksuj <strong>ciasto</strong>.</li><li>Usmaż naleśniki.</li></ul>
    <h3>Wskazówki</h3><p>Podawaj na ciepło.</p>
    <aside><ul><li>Inny przepis</li></ul></aside>
    </body></html>"""
    recipe = recipe_import.parse_recipe_page(page, "https://blog.example/nalesniki")
    assert recipe.title == "Puszyste naleśniki"
    assert recipe.ingredients == ["2 szklanki mąki", "3 jajka", "400 g twarogu"]
    assert recipe.steps == ["Zmiksuj ciasto.", "Usmaż naleśniki."]
    assert recipe.image_url == "https://blog.example/foto.jpg"


def test_parse_blog_style_paragraph_headings():
    """Blog: "Składniki na ...:" i "Wykonanie:" jako pogrubione akapity, kroki w akapitach."""
    page = """
    <article>
    <p><u>Składniki na ciasto:</u></p><ul><li>300 g mąki</li></ul>
    <p>Wszystko zagnieć w misie.</p>
    <p><strong>Składniki na nadzienie:</strong></p><ul><li>1 kg jabłek</li></ul>
    <p><strong>Wykonanie:</strong></p>
    <p>Wyłóż ciasto do formy.</p><p>Piecz 50 minut.</p>
    </article>
    <aside><ul><li>Tagi</li></ul></aside>"""
    recipe = recipe_import.parse_recipe_page(page, "https://blog.example/szarlotka")
    assert recipe.ingredients == ["300 g mąki", "1 kg jabłek"]
    assert recipe.steps == ["Wyłóż ciasto do formy.", "Piecz 50 minut."]


def test_parse_page_without_recipe_returns_none():
    assert recipe_import.parse_recipe_page(_page({"@type": "Article"}), "https://a.example") is None
    assert recipe_import.parse_recipe_page("<html>bez danych</html>", "https://a.example") is None


def test_parse_rejects_non_http_image_and_limits_lists():
    recipe = recipe_import.parse_recipe_page(
        _page(
            {
                "@type": "Recipe",
                "name": "X",
                "image": "javascript:alert(1)",
                "recipeIngredient": [f"składnik {i}" for i in range(150)],
            }
        ),
        "https://a.example",
    )
    assert recipe.image_url is None
    assert len(recipe.ingredients) == 100


# ---------- ochrona przed SSRF ----------

@pytest.mark.parametrize(
    "url",
    [
        "ftp://przepisy.example/plik",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://user:haslo@przepisy.example/",
        "http://przepisy.example:8080/",
        "to nie jest link",
    ],
)
def test_check_url_rejects_unsafe_links(url):
    with pytest.raises(InvalidDataError):
        web_fetch.check_url(url)


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1", "localhost", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254",
        "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fd00::1", "::ffff:127.0.0.1",
    ],
)
def test_private_addresses_are_blocked(host):
    with pytest.raises(InvalidDataError, match="niedostępny"):
        web_fetch.resolve_public_address(host)


def _fake_dns(monkeypatch, table: dict[str, list[str]]):
    real = socket.getaddrinfo

    def getaddrinfo(host, *args, **kwargs):
        if host in table:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in table[host]]
        return real(host, *args, **kwargs)

    monkeypatch.setattr(web_fetch.socket, "getaddrinfo", getaddrinfo)


def test_host_with_any_private_address_is_blocked(monkeypatch):
    _fake_dns(monkeypatch, {"podstep.example": [PUBLIC_IP, "10.0.0.1"]})
    with pytest.raises(InvalidDataError, match="niedostępny"):
        web_fetch.resolve_public_address("podstep.example")


def _mock_transport(monkeypatch, handler):
    monkeypatch.setattr(
        web_fetch, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_fetch_connects_to_checked_ip_with_original_host(monkeypatch):
    _fake_dns(monkeypatch, {"przepisy.example": [PUBLIC_IP]})
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(host=request.url.host, header=request.headers["host"], sni=request.extensions.get("sni_hostname"))
        return httpx.Response(200, html="<html>ok</html>")

    _mock_transport(monkeypatch, handler)
    fetched = web_fetch.fetch("https://przepisy.example/a", max_bytes=1000, accept="*/*", too_large_message="duże")
    assert seen == {"host": PUBLIC_IP, "header": "przepisy.example", "sni": "przepisy.example"}
    assert fetched.data == b"<html>ok</html>" and fetched.content_type == "text/html"


def test_redirect_to_private_address_is_blocked(monkeypatch):
    _fake_dns(monkeypatch, {"przepisy.example": [PUBLIC_IP]})
    _mock_transport(
        monkeypatch,
        lambda request: httpx.Response(302, headers={"Location": "http://127.0.0.1/admin"}),
    )
    with pytest.raises(InvalidDataError, match="niedostępny"):
        web_fetch.fetch("https://przepisy.example/a", max_bytes=1000, accept="*/*", too_large_message="duże")


def test_too_many_redirects_and_size_limit(monkeypatch):
    _fake_dns(monkeypatch, {"przepisy.example": [PUBLIC_IP]})
    _mock_transport(
        monkeypatch, lambda request: httpx.Response(301, headers={"Location": "/znowu"})
    )
    with pytest.raises(InvalidDataError, match="przekierowań"):
        web_fetch.fetch("https://przepisy.example/a", max_bytes=1000, accept="*/*", too_large_message="duże")

    _mock_transport(monkeypatch, lambda request: httpx.Response(200, content=b"x" * 2000))
    with pytest.raises(InvalidDataError, match="duże"):
        web_fetch.fetch("https://przepisy.example/a", max_bytes=1000, accept="*/*", too_large_message="duże")


def test_error_status_is_reported(monkeypatch):
    _fake_dns(monkeypatch, {"przepisy.example": [PUBLIC_IP]})
    _mock_transport(monkeypatch, lambda request: httpx.Response(404))
    with pytest.raises(InvalidDataError, match="404"):
        web_fetch.fetch("https://przepisy.example/a", max_bytes=1000, accept="*/*", too_large_message="duże")


# ---------- endpointy ----------

def _serve(monkeypatch, content: bytes, content_type: str):
    def fake_fetch(url, **kwargs):
        if len(content) > kwargs["max_bytes"]:
            raise web_fetch.FetchError(kwargs["too_large_message"])
        return web_fetch.Fetched(url=url, content_type=content_type, data=content, encoding=None)

    monkeypatch.setattr(recipe_import.web_fetch, "fetch", fake_fetch)


def test_import_endpoint_returns_draft(auth_client, monkeypatch):
    _serve(monkeypatch, _page(RECIPE).encode(), "text/html")
    response = auth_client.post("/api/import-recipe", json={"url": " https://przepisy.example/s "})
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Szarlotka & kruszonka"
    assert body["source_url"] == "https://przepisy.example/s"
    assert auth_client.get("/api/recipes").json() == []  # nic nie zapisano


def test_import_endpoint_page_without_recipe(auth_client, monkeypatch):
    _serve(monkeypatch, b"<html><title>Blog</title></html>", "text/html")
    response = auth_client.post("/api/import-recipe", json={"url": "https://blog.example/"})
    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "url"


def test_import_endpoint_rejects_local_address(auth_client):
    response = auth_client.post("/api/import-recipe", json={"url": "http://127.0.0.1:8000/api/me"})
    assert response.status_code == 422
    response = auth_client.post("/api/import-recipe", json={"url": "http://localhost/"})
    assert response.status_code == 422


def test_image_from_url(auth_client, monkeypatch):
    recipe = create_recipe(auth_client)
    _serve(monkeypatch, make_image_bytes(), "image/jpeg")
    response = auth_client.post(
        f"/api/recipes/{recipe['id']}/image-url", json={"url": "https://cdn.example/a.jpg"}
    )
    assert response.status_code == 200
    image_url = response.json()["image_url"]
    assert image_url.startswith("/media/recipes/") and image_url.endswith(".webp")
    assert auth_client.get(image_url).status_code == 200


def test_image_from_url_rejects_html_and_non_images(auth_client, monkeypatch):
    recipe = create_recipe(auth_client)
    _serve(monkeypatch, b"<html></html>", "text/html")
    response = auth_client.post(
        f"/api/recipes/{recipe['id']}/image-url", json={"url": "https://cdn.example/a"}
    )
    assert response.status_code == 422

    _serve(monkeypatch, b"GIF89a....", "application/octet-stream")
    response = auth_client.post(
        f"/api/recipes/{recipe['id']}/image-url", json={"url": "https://cdn.example/a"}
    )
    assert response.status_code == 415
    assert auth_client.get(f"/api/recipes/{recipe['id']}").json()["image_url"] is None
