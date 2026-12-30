"""Zarządzanie kontem z linii poleceń (brak publicznej rejestracji).

    python -m app.cli create-user <login>
    python -m app.cli set-password <login>

Hasło jest wpisywane interaktywnie (getpass) - nie trafia do historii powłoki ani do logów.
"""

import argparse
import getpass
import re
import sys

from sqlalchemy import delete, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth.passwords import hash_password
from app.models import AuthSession, User

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,50}$")
MIN_PASSWORD_LENGTH = 10


class CliError(Exception):
    pass


def normalize_username(username: str) -> str:
    username = username.strip().lower()
    if not USERNAME_RE.fullmatch(username):
        raise CliError("Login: 3-50 znaków, tylko małe litery, cyfry oraz . _ -")
    return username


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise CliError(f"Hasło musi mieć co najmniej {MIN_PASSWORD_LENGTH} znaków.")


def create_user(db: Session, username: str, password: str) -> User:
    username = normalize_username(username)
    validate_password(password)
    if db.scalar(select(func.count(User.id))):
        raise CliError("Konto już istnieje (aplikacja ma jednego użytkownika). Użyj set-password.")
    user = User(username=username, password_hash=hash_password(password))
    db.add(user)
    db.commit()
    return user


def set_password(db: Session, username: str, password: str) -> None:
    username = normalize_username(username)
    validate_password(password)
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        raise CliError("Nie ma takiego użytkownika.")
    user.password_hash = hash_password(password)
    # Zmiana hasła wylogowuje wszystkie urządzenia.
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    db.commit()


def _prompt_password() -> str:
    first = getpass.getpass("Hasło: ")
    second = getpass.getpass("Powtórz hasło: ")
    if first != second:
        raise CliError("Hasła nie są identyczne.")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Książka Kucharska - konto")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("create-user", "utwórz konto"), ("set-password", "zmień hasło")):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("username")
    args = parser.parse_args(argv)

    from app.database import SessionLocal  # import tu, aby testy mogły używać funkcji bez bazy produkcyjnej

    try:
        password = _prompt_password()
        with SessionLocal() as db:
            if args.command == "create-user":
                create_user(db, args.username, password)
                print("Konto utworzone.")
            else:
                set_password(db, args.username, password)
                print("Hasło zmienione. Wszystkie sesje zostały wylogowane.")
    except CliError as exc:
        print(f"Błąd: {exc}", file=sys.stderr)
        return 1
    except OperationalError:
        print("Błąd bazy danych. Czy wykonano migracje (alembic upgrade head)?", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
