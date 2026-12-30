"""Połączenie z bazą SQLite i sesje SQLAlchemy."""

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")  # SQLite domyślnie NIE egzekwuje kluczy obcych
    cursor.execute("PRAGMA journal_mode=WAL")  # lepsza współbieżność odczyt/zapis
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def create_db_engine(url: str) -> Engine:
    # hide_parameters: nawet przy włączonym logowaniu SQL wartości (np. tokeny) nie trafią do logów.
    engine = create_engine(url, connect_args={"check_same_thread": False}, hide_parameters=True)
    event.listen(engine, "connect", _set_sqlite_pragmas)
    return engine


def _make_engine() -> Engine:
    settings = get_settings()
    settings.data_path.mkdir(parents=True, exist_ok=True)
    return create_db_engine(settings.database_url)


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Zależność FastAPI: jedna sesja bazy na żądanie."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
