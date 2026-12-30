"""Normalizacja tekstu: małe litery, usunięcie polskich znaków diakrytycznych i interpunkcji.

    fold_text("  Mąka   PSZENNA, typ 450 ") -> "maka pszenna typ 450"
"""

import re
import unicodedata

# Litery, których NFKD nie rozkłada na literę bazową + znak diakrytyczny.
_SPECIAL_FOLD = str.maketrans({"ł": "l", "Ł": "l", "ø": "o", "Ø": "o", "ß": "ss"})
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)


def strip_diacritics(text: str) -> str:
    text = text.translate(_SPECIAL_FOLD)
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def fold_text(text: str) -> str:
    """Postać do porównań: małe litery, bez diakrytyków, słowa oddzielone pojedynczą spacją."""
    text = strip_diacritics(text.casefold())
    text = _NON_WORD.sub(" ", text).replace("_", " ")
    return " ".join(text.split())


def clean_display_name(text: str) -> str:
    """Nazwa do wyświetlania: przycięte i zredukowane białe znaki, pierwsza litera wielka."""
    text = " ".join(text.split())
    return text[:1].upper() + text[1:]
