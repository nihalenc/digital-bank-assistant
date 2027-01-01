"""Settings shared by the whole project.

Secrets come from environment variables. Locally they are read from .env;
on Streamlit Community Cloud they come from the app's Secrets page.
"""

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"

BANK_NAME = "Peri Bank"
# Last day of the synthetic data. The assistant treats it as "today", so questions
# such as "geçen ay" keep the same answer whenever they are asked.
DATA_DATE = date(2026, 12, 31)

DOCUMENTS_FOLDER = PROJECT_ROOT / "data" / "documents"
INDEX_FILE = PROJECT_ROOT / "data" / "document_index.npz"

DEFAULT_LLM_MODEL = "gemini-3.5-flash-lite"
EMBEDDING_MODEL = "gemini-embedding-2"
EMBEDDING_SIZE = 768

# Limits applied to every query the model writes.
SQL_MAX_ROWS = 100
SQL_TIMEOUT_SECONDS = 5


class MissingSettingError(RuntimeError):
    """Raised when a feature needs a secret that is not configured."""


@dataclass(frozen=True)
class Settings:
    llm_model: str
    # repr=False keeps secrets out of logs and error messages.
    gemini_api_key: str | None = field(default=None, repr=False)
    database_url: str | None = field(default=None, repr=False)

    def require_api_key(self) -> str:
        if not self.gemini_api_key:
            raise MissingSettingError(
                "GEMINI_API_KEY is not set. Copy .env.example to .env and add your key."
            )
        return self.gemini_api_key

    def require_database_url(self) -> str:
        if not self.database_url:
            raise MissingSettingError(
                "DATABASE_URL is not set. Run: python scripts/create_database.py"
            )
        return self.database_url


def load_settings(env_file: Path = ENV_FILE) -> Settings:
    """Read settings; real environment variables win over the .env file."""
    load_dotenv(env_file)

    def read(name: str) -> str | None:
        return os.getenv(name, "").strip() or None

    return Settings(
        llm_model=read("LLM_MODEL") or DEFAULT_LLM_MODEL,
        gemini_api_key=read("GEMINI_API_KEY"),
        database_url=read("DATABASE_URL"),
    )
