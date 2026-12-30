"""Błędy aplikacji i jednolity format odpowiedzi.

Każdy błąd ma postać:
    {"detail": "Komunikat dla użytkownika", "errors": [{"field": "title", "message": "..."}]}
Pole "errors" pojawia się tylko przy błędach walidacji.
Odpowiedzi nigdy nie zawierają treści wyjątków, ścieżek serwera ani przesłanych wartości.
"""

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    status_code = 400

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class PayloadTooLargeError(AppError):
    status_code = 413


class UnsupportedMediaError(AppError):
    status_code = 415


class InvalidDataError(AppError):
    status_code = 422


_DEFAULT_HTTP_MESSAGES = {
    400: "Nieprawidłowe żądanie.",
    401: "Musisz się zalogować.",
    403: "Brak dostępu.",
    404: "Nie znaleziono.",
    405: "Niedozwolona metoda.",
    413: "Przesłane dane są za duże.",
    415: "Nieobsługiwany format danych.",
    429: "Zbyt wiele żądań. Spróbuj ponownie później.",
}

_VALIDATION_MESSAGES = {
    "missing": "To pole jest wymagane.",
    "string_too_long": "Tekst jest za długi (maks. {max_length} znaków).",
    "too_long": "Za dużo pozycji (maks. {max_length}).",
    "too_short": "Za mało pozycji (min. {min_length}).",
    "int_parsing": "Podaj liczbę całkowitą.",
    "int_type": "Podaj liczbę całkowitą.",
    "int_from_float": "Podaj liczbę całkowitą.",
    "float_parsing": "Podaj liczbę.",
    "float_type": "Podaj liczbę.",
    "finite_number": "Podaj liczbę.",
    "bool_parsing": "Podaj wartość tak/nie.",
    "bool_type": "Podaj wartość tak/nie.",
    "greater_than": "Wartość musi być większa od {gt}.",
    "greater_than_equal": "Wartość nie może być mniejsza niż {ge}.",
    "less_than_equal": "Wartość nie może być większa niż {le}.",
    "literal_error": "Niedozwolona wartość.",
    "extra_forbidden": "Nieznane pole.",
    "json_invalid": "Nieprawidłowy format danych (JSON).",
    "string_type": "Podaj tekst.",
    "list_type": "Podaj listę.",
}

_LOCATION_PREFIXES = frozenset({"body", "query", "path", "header", "cookie"})


def error_body(message: str, errors: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"detail": message}
    if errors:
        body["errors"] = errors
    return body


def _validation_message(error: dict[str, Any]) -> str:
    error_type = error.get("type", "")
    ctx = error.get("ctx") or {}
    if error_type == "value_error" and "error" in ctx:
        return str(ctx["error"])  # komunikaty z naszych walidatorów są po polsku
    if error_type == "string_too_short":
        return "To pole nie może być puste." if ctx.get("min_length") == 1 else (
            "Tekst jest za krótki (min. {min_length} znaków).".format(**ctx)
        )
    template = _VALIDATION_MESSAGES.get(error_type)
    if template is None:
        return "Nieprawidłowa wartość."
    try:
        return template.format(**{key: _format_number(value) for key, value in ctx.items()})
    except (KeyError, IndexError):
        return "Nieprawidłowa wartość."


def _format_number(value: Any) -> Any:
    """0.0 -> "0", 2.5 -> "2,5" (zapis polski)."""
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value).replace(".", ",")
    return value


def _field_name(loc: tuple[Any, ...]) -> str | None:
    parts = list(loc)
    if parts and parts[0] in _LOCATION_PREFIXES:
        parts = parts[1:]
    return ".".join(str(part) for part in parts) or None


async def _app_error(_request: Request, exc: AppError) -> JSONResponse:
    errors = [{"field": exc.field, "message": exc.message}] if exc.field else None
    return JSONResponse(error_body(exc.message, errors), status_code=exc.status_code)


async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Celowo NIE kopiujemy "input" z błędów Pydantic - mógłby zawierać np. hasło.
    errors = [
        {"field": _field_name(tuple(err.get("loc", ()))), "message": _validation_message(err)}
        for err in exc.errors()
    ]
    return JSONResponse(error_body("Popraw zaznaczone pola.", errors), status_code=422)


async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    if not isinstance(detail, str) or detail == HTTPStatus(exc.status_code).phrase:
        detail = _DEFAULT_HTTP_MESSAGES.get(exc.status_code, "Wystąpił błąd.")
    return JSONResponse(error_body(detail), status_code=exc.status_code, headers=exc.headers)


async def _unhandled_error(_request: Request, _exc: Exception) -> JSONResponse:
    # Szczegóły (traceback) trafiają wyłącznie do logu serwera (Uvicorn).
    return JSONResponse(
        error_body("Wystąpił nieoczekiwany błąd serwera. Spróbuj ponownie."), status_code=500
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unhandled_error)
