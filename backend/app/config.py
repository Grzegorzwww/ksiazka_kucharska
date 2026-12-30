"""Konfiguracja aplikacji wczytywana ze zmiennych środowiskowych / pliku .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> katalog główny projektu
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "production", "test"] = "development"
    data_dir: Path = Path("./data")
    public_origin: str = "http://127.0.0.1:8000"
    session_lifetime_days: int = Field(default=30, ge=1, le=365)
    cookie_secure: bool = False
    max_upload_mb: int = Field(default=10, ge=1, le=50)
    # Ufaj nagłówkowi CF-Connecting-IP tylko gdy połączenie przychodzi z localhost
    # (cloudflared działa na tym samym serwerze). Potrzebne do limitu prób logowania.
    trust_proxy_headers: bool = False

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def use_secure_cookies(self) -> bool:
        """W produkcji ciasteczka są zawsze Secure, niezależnie od COOKIE_SECURE."""
        return self.cookie_secure or self.is_production

    @property
    def session_cookie_name(self) -> str:
        # Prefiks __Host- wymusza w przeglądarce: Secure, Path=/ i brak atrybutu Domain.
        return "__Host-pk_session" if self.use_secure_cookies else "pk_session"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def data_path(self) -> Path:
        """Absolutna ścieżka katalogu danych (względne liczone od katalogu projektu)."""
        path = self.data_dir if self.data_dir.is_absolute() else PROJECT_ROOT / self.data_dir
        return path.resolve()

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.data_path / 'paulina_kitchen.db'}"

    @property
    def uploads_path(self) -> Path:
        return self.data_path / "uploads"

    @property
    def recipe_images_path(self) -> Path:
        return self.uploads_path / "recipes"


@lru_cache
def get_settings() -> Settings:
    return Settings()
