"""Ask the assistant a question from the terminal.

    python scripts/ask.py "Geçen ay kaç yeni müşteri geldi?"
"""

import sys
from pathlib import Path

import psycopg

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from bank_assistant.agent import create_agent  # noqa: E402
from bank_assistant.config import MissingSettingError, load_settings  # noqa: E402
from bank_assistant.llm import LLMError  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    question = " ".join(sys.argv[1:])
    if not question:
        print(__doc__)
        return 1
    try:
        answer = create_agent(load_settings()).ask(question)
    except (MissingSettingError, LLMError) as error:
        print(error)
        return 1
    except psycopg.OperationalError as error:
        print(f"Veritabanına bağlanılamadı: {str(error).strip()[:200]}")
        return 1

    for query in answer.queries:
        print(f"\nYorum: {query.interpretation}\nSQL:\n{query.sql}")
        if query.error:
            print(f"Hata: {query.error}")
    print(f"\nCevap: {answer.text}")
    for number, chunk in answer.sources:
        print(f"Kaynak [{number}]: {chunk.document}, sayfa {chunk.page}, {chunk.heading}")
    if answer.unsupported_numbers:
        print(f"Dikkat, kaynaklarda bulunamayan sayı: {', '.join(answer.unsupported_numbers)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
