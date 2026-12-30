"""Wspólne typy pól wejściowych z walidacją."""

from datetime import datetime, timezone
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, StringConstraints

from app.services.text_normalize import fold_text


def _empty_to_none(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _require_letters(value: str) -> str:
    if not fold_text(value):
        raise ValueError("Nazwa musi zawierać litery lub cyfry.")
    return value


def _required(max_length: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)]


def _optional(max_length: int):
    return Annotated[
        Annotated[str, StringConstraints(max_length=max_length)] | None,
        BeforeValidator(_empty_to_none),
    ]


def _name(max_length: int):
    return Annotated[_required(max_length), AfterValidator(_require_letters)]


Title = _name(150)
IngredientName = _name(100)
CategoryName = _name(60)
StepText = _required(2000)
ShortText = _optional(2000)
LongText = _optional(5000)
Unit = _optional(20)


class InputModel(BaseModel):
    """Bazowy model wejścia: nieznane pola są błędem (literówki nie przechodzą po cichu)."""

    model_config = ConfigDict(extra="forbid")


def as_utc(value: datetime) -> datetime:
    """Daty w bazie są w UTC bez strefy - w API zwracamy je jawnie jako UTC."""
    return value.replace(tzinfo=timezone.utc)
