"""Import przepisu ze strony internetowej.

1. Dane schema.org/Recipe zapisane jako JSON-LD (większość dużych stron z przepisami).
2. Gdy ich brak (lub brak w nich składników/kroków): sekcje strony zaczynające się
   nagłówkiem "Składniki" i "Przygotowanie" ("Sposób przygotowania", "Wykonanie"...).

Wynik to szkic do formularza: użytkownik sprawdza go i dopiero wtedy zapisuje.
"""

import html
import json
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

from app.errors import InvalidDataError
from app.schemas.recipe import ImportedRecipe
from app.services import web_fetch
from app.services.text_normalize import fold_text

MAX_HTML_BYTES = 3 * 1024 * 1024
MAX_LINES = 100
MAX_SEARCH_DEPTH = 8
MAX_BLOCKS = 5000

INGREDIENT_HEADINGS = ("skladniki", "lista skladnikow", "ingredients")
STEP_HEADINGS = (
    "przygotowanie", "sposob przygotowania", "sposob wykonania", "wykonanie",
    "instrukcje", "instructions", "directions", "method",
)
_HEADING_TAGS = {f"h{level}": level for level in range(1, 7)}
_BLOCK_TAGS = {"li": "item", "p": "para", **{tag: "heading" for tag in _HEADING_TAGS}}
_SKIP_TAGS = {"script", "style", "noscript", "template", "svg"}

_TAG = re.compile(r"<[^>]+>")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([.,;:!?])")
_BLOCK_END = re.compile(r"<\s*(br|/p|/li|/div|/h\d)\b[^>]*>", re.IGNORECASE)
_STEP_NUMBER = re.compile(r"^(krok\s*\d+\s*[.:)-]?|\d+\s*[.)](?=\s|$)|[-•*–]\s)\s*", re.IGNORECASE)
_DURATION = re.compile(
    r"^P(?:(?P<d>\d+(?:\.\d+)?)D)?(?:T(?:(?P<h>\d+(?:\.\d+)?)H)?(?:(?P<m>\d+(?:\.\d+)?)M)?"
    r"(?:\d+(?:\.\d+)?S)?)?$",
    re.IGNORECASE,
)
_META_CHARSET = re.compile(rb"<meta[^>]+charset=[\"']?([\w-]+)", re.IGNORECASE)


class _PageCollector(HTMLParser):
    """Zbiera bloki JSON-LD, metadane strony oraz uproszczoną treść:
    listę (rodzaj, poziom nagłówka, tekst) dla nagłówków, akapitów i elementów list."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.json_blocks: list[str] = []
        self.meta: dict[str, str] = {}
        self.title = ""
        self.h1 = ""
        self.blocks: list[tuple[str, int, str]] = []
        self._in_json = False
        self._in_title = False
        self._buffer: list[str] = []
        self._skip = 0
        self._block: tuple[str, str, int] | None = None  # (tag, rodzaj, poziom)
        self._block_text: list[str] = []

    def _flush(self) -> None:
        if self._block is not None:
            _, kind, level = self._block
            text = _text("".join(self._block_text), 2000)
            if text and len(self.blocks) < MAX_BLOCKS:
                self.blocks.append((kind, level, text))
                if level == 1 and not self.h1:
                    self.h1 = text
        self._block, self._block_text = None, []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "script" and values.get("type", "").strip().lower() == "application/ld+json":
            self._in_json, self._buffer = True, []
        elif tag in _SKIP_TAGS:
            self._skip += 1
        elif tag == "title" and not self.title:
            self._in_title, self._buffer = True, []
        elif tag == "meta":
            key = (values.get("property") or values.get("name") or "").lower()
            if key in ("og:title", "og:description", "og:image", "description"):
                self.meta.setdefault(key, values.get("content", ""))
        elif tag in _BLOCK_TAGS:
            self._flush()
            self._block = (tag, _BLOCK_TAGS[tag], _HEADING_TAGS.get(tag, 0))
        elif tag == "br" and self._block is not None:
            self._block_text.append(" ")

    def handle_data(self, data: str) -> None:
        if self._in_json or self._in_title:
            self._buffer.append(data)
        elif self._block is not None and not self._skip:
            self._block_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in_json:
            self.json_blocks.append("".join(self._buffer))
            self._in_json = False
        elif tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag == "title" and self._in_title:
            self.title = "".join(self._buffer)
            self._in_title = False
        elif self._block is not None and tag == self._block[0]:
            self._flush()

    def close(self) -> None:
        super().close()
        self._flush()


def _heading_level(kind: str, level: int, text: str, keys: tuple[str, ...]) -> int | None:
    """Poziom nagłówka sekcji (akapit "Składniki:" też się liczy) albo None."""
    folded = fold_text(text)
    if len(folded) > 40 or not any(folded.startswith(key) for key in keys):
        return None
    if kind == "heading":
        return level
    if kind == "para" and (folded in keys or text.rstrip().endswith(":")):
        return 7  # np. <p><strong>Składniki na krem:</strong></p>
    return None


def _section(
    blocks: list[tuple[str, int, str]],
    keys: tuple[str, ...],
    stop_keys: tuple[str, ...],
    kinds: set[str],
) -> list[str]:
    """Treść sekcji od nagłówka pasującego do `keys`.

    Koniec sekcji: nagłówek innej sekcji (`stop_keys`), nagłówek tego samego lub wyższego
    poziomu albo zmiana rodzaju treści (np. z akapitów na listę w pasku bocznym).
    Podnagłówki ("Ciasto", "Składniki na krem:") nie przerywają sekcji.
    """
    for index, (kind, level, text) in enumerate(blocks):
        start_level = _heading_level(kind, level, text, keys)
        if start_level is None:
            continue
        lines: list[str] = []
        content_kind = None
        for next_kind, next_level, next_text in blocks[index + 1:]:
            if _heading_level(next_kind, next_level, next_text, stop_keys) is not None:
                break
            if _heading_level(next_kind, next_level, next_text, keys) is not None:
                continue
            if next_kind == "heading":
                if next_level <= start_level:
                    break
                continue
            if next_kind not in kinds:
                continue
            if content_kind is not None and next_kind != content_kind and len(kinds) > 1:
                break
            content_kind = next_kind
            lines.append(next_text)
            if len(lines) >= MAX_LINES:
                break
        if lines:
            return lines
    return []


def _text(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    value = _TAG.sub(" ", value)
    value = html.unescape(html.unescape(value))  # część stron koduje encje podwójnie
    value = _SPACE_BEFORE_PUNCT.sub(r"\1", " ".join(value.split()))
    return value[:limit]


def _is_recipe(node: dict) -> bool:
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return any(isinstance(item, str) and item.lower() == "recipe" for item in kinds)


def _find_recipe(node: object, depth: int = 0) -> dict | None:
    if depth > MAX_SEARCH_DEPTH:
        return None
    if isinstance(node, dict):
        if _is_recipe(node):
            return node
        children = node.values()
    elif isinstance(node, list):
        children = node
    else:
        return None
    for child in children:
        found = _find_recipe(child, depth + 1)
        if found is not None:
            return found
    return None


def _split_lines(value: str) -> list[str]:
    value = _BLOCK_END.sub("\n", value)
    return [line for line in (_text(part, 2000) for part in value.split("\n")) if line]


def _ingredients(value: object) -> list[str]:
    items = value if isinstance(value, list) else [value]
    lines: list[str] = []
    for item in items:
        if isinstance(item, str):
            lines.extend(_split_lines(item) if "\n" in item or "<" in item else [_text(item, 200)])
    return [line[:200] for line in lines if line][:MAX_LINES]


def _steps(value: object, depth: int = 0) -> list[str]:
    if depth > MAX_SEARCH_DEPTH:
        return []
    if isinstance(value, str):
        lines = _split_lines(value)
    elif isinstance(value, list):
        lines = [line for item in value for line in _steps(item, depth + 1)]
    elif isinstance(value, dict):
        if "itemListElement" in value:  # HowToSection - grupa kroków
            lines = _steps(value["itemListElement"], depth + 1)
        else:  # HowToStep
            lines = _split_lines(str(value.get("text") or value.get("name") or ""))
    else:
        lines = []
    if depth:
        return lines
    cleaned = [_STEP_NUMBER.sub("", line, count=1).strip() for line in lines]
    return [line for line in cleaned if line][:MAX_LINES]


def _minutes(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    match = _DURATION.match(value.strip())
    if not match or not any(match.groupdict().values()):
        return None
    parts = {key: float(number or 0) for key, number in match.groupdict().items()}
    return round(parts["d"] * 1440 + parts["h"] * 60 + parts["m"])


def _preparation_time(recipe: dict) -> int | None:
    total = _minutes(recipe.get("totalTime"))
    if not total:
        total = (_minutes(recipe.get("prepTime")) or 0) + (_minutes(recipe.get("cookTime")) or 0)
    return min(total, 10_080) if total else None


def _servings(value: object) -> int | None:
    for item in value if isinstance(value, list) else [value]:
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            number = int(item)
        else:
            match = re.search(r"\d+", str(item or ""))
            number = int(match.group()) if match else 0
        if 1 <= number <= 100:
            return number
    return None


def _image_url(value: object, base_url: str, depth: int = 0) -> str | None:
    if depth > 3:
        return None
    if isinstance(value, str) and value.strip():
        url = urljoin(base_url, html.unescape(value.strip()))
        return url if url.startswith(("http://", "https://")) and len(url) <= 2000 else None
    if isinstance(value, list):
        for item in value:
            url = _image_url(item, base_url, depth + 1)
            if url:
                return url
    if isinstance(value, dict):
        return _image_url(value.get("url") or value.get("contentUrl"), base_url, depth + 1)
    return None


def _decode(data: bytes, encoding: str | None) -> str:
    if not encoding:
        match = _META_CHARSET.search(data[:4096])
        encoding = match.group(1).decode("ascii") if match else "utf-8"
    try:
        return data.decode(encoding, errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


def parse_recipe_page(page: str, url: str) -> ImportedRecipe | None:
    collector = _PageCollector()
    collector.feed(page)
    collector.close()

    recipe: dict = {}
    for block in collector.json_blocks:
        try:
            data = json.loads(block.strip(), strict=False)
        except ValueError:
            continue
        found = _find_recipe(data)
        if found is not None:
            recipe = found
            break

    ingredients = _ingredients(recipe.get("recipeIngredient") or recipe.get("ingredients"))
    if not ingredients:
        ingredients = _ingredients(
            _section(collector.blocks, INGREDIENT_HEADINGS, STEP_HEADINGS, {"item"})
        )
    steps = _steps(recipe.get("recipeInstructions"))
    if not steps:
        steps = _steps(
            _section(collector.blocks, STEP_HEADINGS, INGREDIENT_HEADINGS, {"item", "para"})
        )
    if not recipe and not (ingredients and steps):
        return None

    title = (
        _text(recipe.get("name"), 150)
        or _text(collector.h1, 150)
        or _text(collector.meta.get("og:title"), 150)
        or _text(collector.title, 150)
        or "Przepis z internetu"
    )
    description = (
        _text(recipe.get("description"), 2000)
        or _text(collector.meta.get("og:description") or collector.meta.get("description"), 2000)
        or None
    )
    image = _image_url(recipe.get("image"), url) or _image_url(collector.meta.get("og:image"), url)
    return ImportedRecipe(
        title=title,
        description=description,
        ingredients=ingredients,
        steps=steps,
        servings=_servings(recipe.get("recipeYield")),
        preparation_time=_preparation_time(recipe),
        image_url=image,
        source_url=url,
    )


def import_recipe(url: str) -> ImportedRecipe:
    fetched = web_fetch.fetch(
        url,
        max_bytes=MAX_HTML_BYTES,
        accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
        too_large_message="Strona jest za duża, aby ją odczytać.",
    )
    if fetched.content_type and "html" not in fetched.content_type:
        raise InvalidDataError("Pod tym linkiem nie ma strony z przepisem.", field="url")
    recipe = parse_recipe_page(_decode(fetched.data, fetched.encoding), url)
    if recipe is None:
        raise InvalidDataError(
            "Nie udało się odczytać przepisu z tej strony. "
            "Skopiuj składniki i kroki ręcznie - wystarczy je wkleić do formularza.",
            field="url",
        )
    return recipe


def download_image(url: str, max_bytes: int, max_mb: int) -> bytes:
    fetched = web_fetch.fetch(
        url,
        max_bytes=max_bytes,
        accept="image/webp,image/jpeg,image/png,image/*;q=0.8",
        too_large_message=f"Zdjęcie jest za duże (maks. {max_mb} MB).",
    )
    if fetched.content_type.startswith("text/"):
        raise InvalidDataError("Pod tym linkiem nie ma zdjęcia.", field="url")
    return fetched.data
