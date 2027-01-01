"""Check that this computer is ready to run the project.

    python scripts/check_setup.py          computer and database checks
    python scripts/check_setup.py --live   also sends one small request to Gemini
"""

import argparse
import importlib
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

MIN_PYTHON = (3, 11)
PACKAGES = [
    "google.genai", "dotenv", "sqlglot", "fpdf", "pypdf",
    "psycopg", "numpy", "streamlit", "pandas", "plotly", "pytest",
]


def check_python() -> tuple[bool, str]:
    version = ".".join(map(str, sys.version_info[:3]))
    return sys.version_info >= MIN_PYTHON, f"Python {version} (3.11 or newer needed)"


def check_packages() -> tuple[bool, str]:
    missing = []
    for name in PACKAGES:
        try:
            importlib.import_module(name)
        except ImportError:
            missing.append(name)
    if missing:
        return False, f"Missing: {', '.join(missing)}. Run: pip install -r requirements.txt"
    return True, f"All {len(PACKAGES)} packages can be imported"


def check_env_is_ignored() -> tuple[bool, str]:
    gitignore = PROJECT_ROOT / ".gitignore"
    lines = gitignore.read_text(encoding="utf-8").splitlines() if gitignore.exists() else []
    if ".env" in lines:
        return True, ".env is listed in .gitignore"
    return False, "Add .env to .gitignore before you commit anything"


def check_read_only_database() -> tuple[bool, str]:
    """Try to delete data with the assistant's user; PostgreSQL must refuse."""
    import psycopg

    from bank_assistant.config import MissingSettingError, load_settings

    try:
        url = load_settings().require_database_url()
        with psycopg.connect(url, connect_timeout=20) as connection:
            count = connection.execute("SELECT count(*) FROM islemler").fetchone()[0]
            connection.rollback()
            # Leave read-only mode, to prove the permissions work on their own.
            connection.execute("SET TRANSACTION READ WRITE")
            try:
                connection.execute("DELETE FROM islemler")
            except psycopg.errors.InsufficientPrivilege:
                return True, f"PostgreSQL: {count:,} transactions readable, DELETE is refused"
            finally:
                connection.rollback()
    except MissingSettingError as error:
        return False, str(error)
    except psycopg.Error as error:
        return False, f"PostgreSQL problem: {str(error).strip()[:200]}"
    return False, "The assistant's user can delete data. Run scripts/create_database.py again"


def check_document_index() -> tuple[bool, str]:
    from bank_assistant.config import DOCUMENTS_FOLDER, INDEX_FILE
    from bank_assistant.doc_tool import load_index, read_documents

    chunks = read_documents(DOCUMENTS_FOLDER)
    if load_index(INDEX_FILE, chunks) is None:
        return False, "Search index is missing or old. Run: python scripts/build_index.py"
    return True, f"Search index is up to date ({len(chunks)} sections)"


def check_live_request() -> tuple[bool, str]:
    from google import genai

    from bank_assistant.config import MissingSettingError, load_settings

    settings = load_settings()
    try:
        client = genai.Client(api_key=settings.require_api_key())
        reply = client.models.generate_content(
            model=settings.llm_model, contents="Yalnızca 'hazır' yaz."
        )
    except MissingSettingError as error:
        return False, str(error)
    except Exception as error:  # Any network or API failure means "not ready".
        return False, f"Gemini request failed: {type(error).__name__}: {str(error)[:200]}"
    return True, f"{settings.llm_model} answered: {(reply.text or '').strip()}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the project setup.")
    parser.add_argument("--live", action="store_true", help="send one request to Gemini")
    args = parser.parse_args()

    # Turkish characters must print on Windows consoles too.
    sys.stdout.reconfigure(encoding="utf-8")

    checks = [check_python, check_packages, check_env_is_ignored, check_read_only_database,
              check_document_index]
    if args.live:
        checks.append(check_live_request)

    all_ok = True
    for check in checks:
        ok, message = check()
        all_ok &= ok
        print(f"[{'OK' if ok else 'FAIL'}] {message}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
