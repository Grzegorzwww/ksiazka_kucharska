"""Bezpieczne pobieranie stron i zdjęć z internetu (import przepisu, zdjęcie z linku).

Ochrona przed SSRF (żeby link nie posłużył do zajrzenia do sieci serwera):
- tylko http/https, standardowe porty, bez loginu/hasła w adresie,
- nazwa hosta jest rozwiązywana tutaj; WSZYSTKIE adresy muszą być publiczne
  (bez localhost, sieci prywatnych, link-local, multicast itp.),
- połączenie idzie na sprawdzony adres IP (nagłówek Host i SNI = oryginalna nazwa),
  więc DNS nie może "podmienić" adresu między sprawdzeniem a połączeniem,
- przekierowania obsługiwane ręcznie - każde sprawdzane od nowa, maks. MAX_REDIRECTS,
- limit czasu i rozmiaru odpowiedzi; zmienne środowiskowe proxy są ignorowane.
"""

import ipaddress
import socket
import time
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from app.errors import InvalidDataError

TIMEOUT = httpx.Timeout(10.0, connect=5.0)
TOTAL_TIME_LIMIT = 20.0  # sekundy na całe pobieranie (także powolne "kapanie" danych)
MAX_REDIRECTS = 4
ALLOWED_PORTS = {None, 80, 443}
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 KsiazkaKucharska/1.0"
)


class FetchError(InvalidDataError):
    def __init__(self, message: str) -> None:
        super().__init__(message, field="url")


@dataclass(frozen=True)
class Fetched:
    url: str
    content_type: str
    data: bytes
    encoding: str | None


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved)


def resolve_public_address(host: str) -> str:
    """Adres IP hosta; błąd, jeśli którykolwiek z adresów nie jest publiczny."""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise FetchError("Nie znaleziono strony o tym adresie.") from None
    addresses = sorted({info[4][0] for info in infos})
    if not addresses or not all(_is_public(address) for address in addresses):
        raise FetchError("Ten adres jest niedostępny.")
    ipv4 = [address for address in addresses if ":" not in address]
    return (ipv4 or addresses)[0]


def check_url(url: str) -> httpx.URL:
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, TypeError, ValueError):
        raise FetchError("Nieprawidłowy link.") from None
    if parsed.scheme not in ("http", "https"):
        raise FetchError("Link musi zaczynać się od http:// lub https://.")
    if not parsed.host or parsed.userinfo:
        raise FetchError("Nieprawidłowy link.")
    if parsed.port not in ALLOWED_PORTS:
        raise FetchError("Ten adres jest niedostępny.")
    return parsed


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, follow_redirects=False, trust_env=False)


def fetch(url: str, *, max_bytes: int, accept: str, too_large_message: str) -> Fetched:
    deadline = time.monotonic() + TOTAL_TIME_LIMIT
    current = url
    with _client() as client:
        for _ in range(MAX_REDIRECTS + 1):
            parsed = check_url(current)
            host = parsed.raw_host.decode("ascii")
            address = resolve_public_address(host)
            headers = {
                "Host": host if parsed.port is None else f"{host}:{parsed.port}",
                "User-Agent": USER_AGENT,
                "Accept": accept,
                "Accept-Language": "pl,en;q=0.5",
            }
            extensions = {"sni_hostname": host} if parsed.scheme == "https" else None
            try:
                with client.stream(
                    "GET", parsed.copy_with(host=address), headers=headers, extensions=extensions
                ) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError("Strona odpowiedziała nieprawidłowym przekierowaniem.")
                        current = urljoin(str(parsed), location)
                        continue
                    if response.status_code != 200:
                        raise FetchError(
                            f"Strona odpowiedziała błędem ({response.status_code}). "
                            "Sprawdź, czy link jest poprawny."
                        )
                    declared = response.headers.get("content-length", "")
                    if declared.isdigit() and int(declared) > max_bytes:
                        raise FetchError(too_large_message)
                    chunks: list[bytes] = []
                    size = 0
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > max_bytes:
                            raise FetchError(too_large_message)
                        if time.monotonic() > deadline:
                            raise FetchError("Strona odpowiada zbyt wolno.")
                        chunks.append(chunk)
                    content_type = response.headers.get("content-type", "")
                    return Fetched(
                        url=str(parsed),
                        content_type=content_type.split(";", 1)[0].strip().lower(),
                        data=b"".join(chunks),
                        encoding=response.charset_encoding,
                    )
            except httpx.TimeoutException:
                raise FetchError("Strona odpowiada zbyt wolno.") from None
            except httpx.HTTPError:
                raise FetchError("Nie udało się połączyć ze stroną.") from None
    raise FetchError("Za dużo przekierowań.")
