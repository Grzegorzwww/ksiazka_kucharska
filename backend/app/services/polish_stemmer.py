"""Lekki stemmer polskich nazw składników (bez NLP, oparty na regułach).

Cel: różne odmiany tego samego słowa mają ten sam klucz, np.
    jajko / jajka / jajek / jajkiem  -> "jajk"
    mleko / mleka / mlekiem          -> "mlek"
    czosnek / czosnku                -> "czosnk"
    mąka pszenna / mąki pszennej     -> "maka pszenn"

Algorytm dla każdego słowa (tekst już po fold_text, czyli bez diakrytyków):
    1. Jeśli słowo jest w EXCEPTIONS - zwróć zapisany klucz.
    2. Odetnij najdłuższą pasującą końcówkę fleksyjną z SUFFIXES,
       o ile zostanie temat o długości >= MIN_STEM_LENGTH.
    3. Usuń "ruchome e" w końcówce -ek (czosnek -> czosnk, jajek -> jajk).

Rozbudowa: dopisz wyjątki do EXCEPTIONS lub końcówki do SUFFIXES.
UWAGA: zmiana reguł zmienia klucze - po zmianie trzeba przeliczyć
kolumnę ingredients.match_key (migracja danych).
"""

from app.services.text_normalize import fold_text

MIN_STEM_LENGTH = 3

# Formy, których reguły nie obsłużą poprawnie lub które dałyby kolizję.
# Klucze i wartości bez polskich znaków.
EXCEPTIONS: dict[str, str] = {
    # mąka (maka) vs mak (mak, maku, makiem -> "mak")
    "maka": "maka",
    "maki": "maka",
    "make": "maka",
    "makami": "maka",
    "mace": "maka",
    # ruchome "e" przed spółgłoską inną niż "k": cukier / cukru, ocet / octu
    "cukier": "cukr",
    "ocet": "oct",
    # jajo / jaja -> to samo co jajko / jajka
    "jajo": "jajk",
    "jaja": "jajk",
    "jaj": "jajk",
    "jajem": "jajk",
    "jaju": "jajk",
    "jajami": "jajk",
    "jajach": "jajk",
}

# Końcówki fleksyjne rzeczowników i przymiotników (po usunięciu diakrytyków).
# Kolejność nie ma znaczenia - zawsze wybierana jest najdłuższa pasująca.
# Warianty z "i" obsługują tematy miękkie: dynia/dyni/dynie/dyniami,
# włoskie/włoskiego/włoskiej, śmietana/śmietanie.
SUFFIXES: tuple[str, ...] = (
    "iego", "iemu", "iami", "iach",
    "ami", "ach", "ego", "emu", "ymi", "imi", "ych", "ich", "iem", "owi", "iej",
    "ow", "om", "em", "ej", "ym", "im", "ie", "ia",
    "a", "e", "i", "o", "u", "y",
)
_SUFFIXES_BY_LENGTH = sorted(SUFFIXES, key=len, reverse=True)

_VOWELS = set("aeiouy")


def stem_word(word: str) -> str:
    if word in EXCEPTIONS:
        return EXCEPTIONS[word]
    if word.isdigit():
        return word

    stem = word
    for suffix in _SUFFIXES_BY_LENGTH:
        if word.endswith(suffix) and len(word) - len(suffix) >= MIN_STEM_LENGTH:
            stem = word[: -len(suffix)]
            break

    # Ruchome "e": spółgłoska + "ek" na końcu formy bez końcówki -> usuń "e"
    # (czosnek -> czosnk). Nie dotyczy tematów po odcięciu końcówki (mleka -> mlek).
    if stem == word and len(stem) >= 4 and stem.endswith("ek") and stem[-3] not in _VOWELS:
        stem = stem[:-2] + "k"
    return stem


def ingredient_key(name: str) -> str:
    """Klucz dopasowania składnika - wspólny dla wszystkich odmian nazwy."""
    return " ".join(stem_word(word) for word in fold_text(name).split())
