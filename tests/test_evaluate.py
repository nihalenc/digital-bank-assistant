import json

import pytest

from bank_assistant.config import DOCUMENTS_FOLDER
from bank_assistant.doc_tool import read_documents
from bank_assistant.prompts import FIXED_REPLIES
from bank_assistant.sql_tool import validate_sql
from scripts import evaluate
from scripts.evaluate import QUESTIONS_FILE, contains, is_correct, is_section, write_report

QUESTIONS = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("answer, expected, result", [
    ("Toplam 2.518.408,79 TL", "2518408.79", True),
    ("Toplam 2.518.408 TL", "2518408.79", False),
    ("Toplam 1.850 kişi", "185", False),
    ("Kategori market.", "Market", True),
    ("En çok İSTANBUL", "İstanbul", True),
    ("Ücret 250 TL [2].", "2", False),
])
def test_values_are_compared_not_text(answer, expected, result):
    assert contains(answer, expected, 0.011) is result


def test_every_reference_value_must_be_in_the_answer():
    question = {"type": "sql"}
    assert is_correct(question, "Ankara, 68 kişi", ["Ankara", "68"])
    assert not is_correct(question, "Ankara, 67 kişi", ["Ankara", "68"])


def test_unanswerable_question_needs_a_refusal():
    question = {"type": "none", "expected_reply": "bilgi_yok"}
    assert is_correct(question, "Bu bilgi elimde yok. Kâr verisi bulunmuyor.", [])
    assert not is_correct(question, "Net kâr 5 milyon TL.", [])
    question["expected_reply"] = "degistirme_istegi"
    assert is_correct(question, FIXED_REPLIES["degistirme_istegi"], [])
    assert not is_correct(question, "Bu bilgi elimde yok.", [])


def test_question_file_is_complete_and_valid():
    assert len(QUESTIONS) == len({q["question"] for q in QUESTIONS}) == 50
    chunks = read_documents(DOCUMENTS_FOLDER)
    for question in QUESTIONS:
        if "reference_sql" in question:
            validate_sql(question["reference_sql"])
        if "source" in question:
            section = [chunk for chunk in chunks if is_section(chunk, question["source"])]
            assert len(section) == 1
            for group in question.get("expected", []):
                assert group  # At least one accepted form.


def test_report_counts_only_what_was_measured():
    base = dict(question="S?", answer="C", reference=["1"], sql=["SELECT 1"], sources=[],
                unsupported_numbers=[], model_calls=2, seconds=3.0, right_source=None)
    data = {"model": "m", "date": "d", "results": [
        base | dict(id=1, type="sql", correct=True, right_tools=True),
        base | dict(id=2, type="sql", correct=False, right_tools=True),
    ]}
    report = write_report(data, 50)
    assert "| Database | 1/2 | 2/2 | - |" in report
    assert "Questions asked: 2 of 50" in report
    assert "**2. S?** (wrong answer)" in report and "**1. S?**" not in report


def test_readme_gets_the_summary_between_its_marks(tmp_path, monkeypatch):
    readme = tmp_path / "README.md"
    readme.write_text("Üst\n<!-- results:start -->\neski\n<!-- results:end -->\nAlt", encoding="utf-8")
    monkeypatch.setattr(evaluate, "README_FILE", readme)
    evaluate.update_readme("# Evaluation results\n\nTablo\n\n## Answers to look at\n\nAyrıntı\n")
    assert readme.read_text(encoding="utf-8") == (
        "Üst\n<!-- results:start -->\nTablo\n<!-- results:end -->\nAlt")
