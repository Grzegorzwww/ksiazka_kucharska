"""Wspólne fixtury testów.

Izolacja od prawdziwej bazy:
- zmienne środowiskowe ustawiane PRZED importem aplikacji (nadpisują .env),
- DATA_DIR wskazuje na katalog tymczasowy; asercja przerywa testy, gdyby było inaczej,
- schemat tworzony prawdziwymi migracjami Alembic do bazy-wzorca, a każdy test
  dostaje świeżą kopię w swoim tmp_path (z osobnym katalogiem na zdjęcia).
"""

import os
import shutil
import tempfile
from pathlib import Path

_TEST_ROOT = Path(tempfile.mkdtemp(prefix="paulina-kitchen-tests-"))
os.environ.update(
    {
        "APP_ENV": "test",
        "DATA_DIR": str(_TEST_ROOT / "data"),
        "PUBLIC_ORIGIN": "http://testserver",
        "COOKIE_SECURE": "false",
        "TRUST_PROXY_HEADERS": "false",
        "SESSION_LIFETIME_DAYS": "30",
        "MAX_UPLOAD_MB": "10",
    }
)

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.cli import create_user  # noqa: E402
from app.config import PROJECT_ROOT, get_settings  # noqa: E402
from app.database import create_db_engine, get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.helpers import PASSWORD, USERNAME, login  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]

_settings = get_settings()
assert _settings.data_path.is_relative_to(_TEST_ROOT), "Testy nie mogą używać prawdziwego DATA_DIR!"
assert not _settings.data_path.is_relative_to(PROJECT_ROOT)


@pytest.fixture(scope="session")
def template_db() -> Path:
    path = _TEST_ROOT / "template.db"
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{path}")
    command.upgrade(config, "head")
    yield path
    shutil.rmtree(_TEST_ROOT, ignore_errors=True)


@pytest.fixture
def session_factory(template_db, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)  # zdjęcia -> tmp_path/uploads
    db_file = tmp_path / "paulina_kitchen.db"
    shutil.copy(template_db, db_file)
    engine = create_db_engine(f"sqlite:///{db_file}")
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def db(session_factory):
    session = session_factory()
    yield session
    session.close()


@pytest.fixture
def make_app(session_factory):
    """Fabryka instancji aplikacji podpiętych do bazy testowej (np. do symulacji restartu)."""

    def _make():
        app = create_app()

        def _get_test_db():
            session = session_factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = _get_test_db
        return app

    return _make


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def user(db):
    return create_user(db, USERNAME, PASSWORD)


@pytest.fixture
def auth_client(client, user):
    """Zalogowany klient z ustawionym nagłówkiem CSRF."""
    response = login(client)
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return client
