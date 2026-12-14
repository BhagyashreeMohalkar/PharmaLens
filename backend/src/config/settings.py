"""Application settings loaded from environment variables and .env."""

from functools import lru_cache
import logging
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve repository root: d:\PharmaLens\backend\src\config\settings.py -> parents[3]
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Central configuration for the PharmaLens backend."""

    app_name: str = "PharmaLens"
    environment: str = "development"
    log_level: str = "INFO"

    database_url: str = "sqlite:///data/pharmalens.db"
    raw_upload_dir: str = "data/raw"
    chroma_persist_dir: str = "data/chroma"
    max_upload_size_mb: int = 20

    embedding_model: str = "all-MiniLM-L6-v2"
    chunk_size: int = 800
    chunk_overlap: int = 150
    min_similarity_score: float = 0.25
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    cors_origins: str = "http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def resolve_path(self, configured_path: str) -> Path:
        """Resolve a relative path against the repository root."""
        path = Path(configured_path)
        if path.is_absolute():
            return path
        return (PROJECT_ROOT / path).resolve()

    @property
    def raw_upload_path(self) -> Path:
        """Absolute path where uploaded PDFs are stored."""
        return self.resolve_path(self.raw_upload_dir)

    @property
    def chroma_persist_path(self) -> Path:
        """Absolute path where ChromaDB stores vector collections."""
        return self.resolve_path(self.chroma_persist_dir)

    @property
    def resolved_database_url(self) -> str:
        """Return an absolute SQLite URL when a relative SQLite path is configured."""
        prefix = "sqlite:///"
        if not self.database_url.startswith(prefix):
            return self.database_url
        raw_db_path = self.database_url[len(prefix):]
        if raw_db_path == ":memory:" or Path(raw_db_path).is_absolute():
            return self.database_url
        abs_db_path = (PROJECT_ROOT / raw_db_path).resolve()
        return f"sqlite:///{abs_db_path.as_posix()}"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def llm_configured(self) -> bool:
        """Whether a Gemini API key has been provided."""
        return bool(self.gemini_api_key.strip())


def configure_logging(level: str = "INFO") -> None:
    """Configure consistent application-wide logging."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
