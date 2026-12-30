"""Hashowanie haseł algorytmem Argon2id (argon2-cffi, parametry domyślne biblioteki)."""

from functools import cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


@cache
def _dummy_hash() -> str:
    return _hasher.hash("dummy-password-for-timing")


def dummy_verify(password: str) -> None:
    """Wyrównanie czasu odpowiedzi, gdy login nie istnieje (utrudnia zgadywanie loginu)."""
    verify_password(_dummy_hash(), password)
