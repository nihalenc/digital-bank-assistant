import pytest

from bank_assistant.config import DEFAULT_LLM_MODEL, MissingSettingError, load_settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    # setenv first, so monkeypatch also undoes what load_dotenv adds during a test.
    for name in ("GEMINI_API_KEY", "DATABASE_URL", "LLM_MODEL"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)


def write_env(tmp_path, text):
    env_file = tmp_path / ".env"
    env_file.write_text(text, encoding="utf-8")
    return env_file


def test_reads_key_and_model_from_env_file(tmp_path):
    settings = load_settings(write_env(tmp_path, "GEMINI_API_KEY=abc\nLLM_MODEL=other-model\n"))
    assert settings.require_api_key() == "abc"
    assert settings.llm_model == "other-model"


def test_environment_variable_wins_over_env_file(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "from-environment")
    settings = load_settings(write_env(tmp_path, "GEMINI_API_KEY=from-file\n"))
    assert settings.gemini_api_key == "from-environment"


def test_missing_or_blank_key_gives_a_clear_error(tmp_path):
    settings = load_settings(write_env(tmp_path, "GEMINI_API_KEY=   \n"))
    assert settings.llm_model == DEFAULT_LLM_MODEL
    with pytest.raises(MissingSettingError, match=".env.example"):
        settings.require_api_key()


def test_secrets_are_not_shown_when_settings_are_printed(tmp_path):
    text = "GEMINI_API_KEY=secret-key\nDATABASE_URL=postgresql://user:secret-pw@host/db\n"
    settings = load_settings(write_env(tmp_path, text))
    assert settings.require_database_url().endswith("@host/db")
    assert "secret" not in repr(settings)
