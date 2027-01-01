"""Ask 50 questions with known answers and measure how the assistant does.

    python scripts/evaluate.py             ask the questions that have no result yet
    python scripts/evaluate.py --fresh     forget old results and start again
    python scripts/evaluate.py --report    only rewrite the report

Correct numbers come from hand-written SQL that runs during the evaluation. Results
are saved after every question, so a full quota only pauses the work.
"""

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

import psycopg

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from bank_assistant.agent import CITATION, NUMBER, create_agent, parse_number  # noqa: E402
from bank_assistant.config import (  # noqa: E402
    DOCUMENTS_FOLDER, MissingSettingError, load_settings,
)
from bank_assistant.doc_tool import DocumentSearch, read_documents  # noqa: E402
from bank_assistant.llm import LLMError, QuotaError  # noqa: E402
from bank_assistant.prompts import FIXED_REPLIES, NO_INFORMATION  # noqa: E402
from bank_assistant.sql_tool import validate_sql  # noqa: E402

FOLDER = PROJECT_ROOT / "evaluation"
QUESTIONS_FILE = FOLDER / "questions.json"
RESULTS_FILE = FOLDER / "results.json"
REPORT_FILE = FOLDER / "results.md"
README_FILE = PROJECT_ROOT / "README.md"
README_MARKS = "<!-- results:start -->\n", "<!-- results:end -->"

SECONDS_PER_CALL = 7  # Stays under 10 model requests per minute.
QUOTA_WAIT_SECONDS = 65
QUOTA_RETRIES = 2

EXPECTED_TOOLS = {"sql": {"sql"}, "document": {"belge"}, "both": {"sql", "belge"}}
TYPE_NAMES = {"sql": "Database", "document": "Documents", "both": "Both", "none": "No answer"}


# --- grading -----------------------------------------------------------------------


def lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def contains(answer: str, expected: object, tolerance: float) -> bool:
    """Is this number or word in the answer? 2.518.408,79 and 2518408.79 are equal."""
    answer = CITATION.sub("", answer)
    value = parse_number(str(expected))
    if isinstance(value, str):
        return lower(value) in lower(answer)
    numbers = [parse_number(text) for text in NUMBER.findall(answer)]
    return any(isinstance(n, float) and abs(n - value) <= tolerance for n in numbers)


def is_correct(question: dict, answer: str, reference: list) -> bool:
    if question["type"] == "none":
        accepted = [FIXED_REPLIES[question["expected_reply"]]] \
            if question["expected_reply"] == "degistirme_istegi" \
            else [NO_INFORMATION, FIXED_REPLIES["konu_disi"]]
        return answer.startswith(tuple(accepted))
    if answer.startswith(NO_INFORMATION):
        return False
    tolerance = question.get("tolerance", 0.011)
    groups = question.get("expected") or [[value] for value in reference]
    return all(any(contains(answer, option, tolerance) for option in group) for group in groups)


def is_section(chunk, source: list) -> bool:
    return chunk.document == source[0] and chunk.heading.startswith(f"{source[1]}. ")


def grade(question: dict, answer, reference: list) -> dict:
    expected_tools = EXPECTED_TOOLS.get(question["type"])
    source = question.get("source")
    return {
        "correct": is_correct(question, answer.text, reference),
        "right_tools": None if expected_tools is None else answer.tools == expected_tools,
        "right_source": None if source is None
        else any(is_section(chunk, source) for _, chunk in answer.sources),
    }


# --- asking ------------------------------------------------------------------------


def reference_values(agent, question: dict) -> list:
    if "reference_sql" not in question:
        return []
    rows = agent.database.run(validate_sql(question["reference_sql"])).rows
    return [str(value) for row in rows for value in row]


def ask_patiently(agent, text: str):
    for attempt in range(QUOTA_RETRIES + 1):
        try:
            return agent.ask(text)
        except QuotaError:
            if attempt == QUOTA_RETRIES:
                raise
            print("   Usage limit reached, waiting one minute...")
            time.sleep(QUOTA_WAIT_SECONDS)


def evaluate(agent, question: dict) -> dict:
    reference = reference_values(agent, question)
    started = time.monotonic()
    answer = ask_patiently(agent, question["question"])
    return {
        "id": question["id"],
        "question": question["question"],
        "type": question["type"],
        "reference": reference,
        "answer": answer.text,
        "sql": [query.sql for query in answer.queries],
        "sql_errors": [query.error for query in answer.queries if query.error],
        "sources": [f"{c.document}, sayfa {c.page}, {c.heading}" for _, c in answer.sources],
        "unsupported_numbers": answer.unsupported_numbers,
        "model_calls": answer.model_calls,
        "seconds": round(time.monotonic() - started, 1),
        **grade(question, answer, reference),
    }


# --- report --------------------------------------------------------------------------


def one_line(text: str) -> str:
    return " ".join(text.split())


def share(results: list[dict], key: str) -> str:
    values = [result[key] for result in results if result[key] is not None]
    return f"{sum(values)}/{len(values)}" if values else "-"


def search_quality(questions: list[dict], documents: DocumentSearch) -> tuple[int, int, int]:
    """How often the right section is first, and among the five sections the model reads."""
    first = top = total = 0
    for question in questions:
        if "source" in question:
            found = [is_section(chunk, question["source"])
                     for chunk in documents.search(question["question"])]
            total += 1
            first += found[:1] == [True]
            top += any(found)
    return first, top, total


def write_report(data: dict, question_count: int) -> str:
    results = sorted(data["results"], key=lambda result: result["id"])
    lines = [
        "# Evaluation results", "",
        f"Model: `{data['model']}`. Date: {data['date']}. "
        f"Questions asked: {len(results)} of {question_count}.", "",
        "| Question type | Correct answer | Right tools | Right source cited |",
        "|---|---|---|---|",
    ]
    for kind, name in TYPE_NAMES.items():
        group = [result for result in results if result["type"] == kind]
        if group:
            lines.append(f"| {name} | {share(group, 'correct')} | {share(group, 'right_tools')} "
                         f"| {share(group, 'right_source')} |")
    lines.append(f"| **Total** | **{share(results, 'correct')}** | {share(results, 'right_tools')} "
                 f"| {share(results, 'right_source')} |")

    calls = sum(result["model_calls"] for result in results)
    seconds = sorted(result["seconds"] for result in results)
    lines += ["", f"Model requests per question: {calls / len(results):.1f} on average. "
              f"Median response time: {seconds[len(seconds) // 2]:.1f} seconds.", ""]

    if data.get("search"):
        lines += ["## Document search", "",
                  "Is the section with the answer first, and is it among the five sections "
                  "the model reads?", "",
                  "| Method | First | In the first five |", "|---|---|---|"]
        for name, (first, top, total) in data["search"].items():
            lines.append(f"| {name} | {first}/{total} | {top}/{total} |")
        lines.append("")

    wrong = [r for r in results if not r["correct"] or r["right_tools"] is False
             or r["right_source"] is False or r["unsupported_numbers"]]
    lines += ["## Answers to look at", ""]
    if not wrong:
        lines.append("None.")
    for r in wrong:
        problems = [text for test, text in [
            (not r["correct"], "wrong answer"), (r["right_tools"] is False, "unexpected tools"),
            (r["right_source"] is False, "expected source not cited"),
            (r["unsupported_numbers"], "number not found in the tool results"),
        ] if test]
        lines += [f"**{r['id']}. {r['question']}** ({', '.join(problems)})", "",
                  f"- Answer: {one_line(r['answer'])}"]
        if r["reference"]:
            lines.append(f"- Reference: {', '.join(r['reference'])}")
        if r["sources"]:
            lines.append(f"- Cited: {'; '.join(r['sources'])}")
        lines += [f"- SQL: `{one_line(sql)}`" for sql in r["sql"]] + [""]
    return "\n".join(lines).rstrip() + "\n"


def update_readme(report: str) -> None:
    """Copy the summary, without the list of single answers, between the marks in the README."""
    start, end = README_MARKS
    before, _, rest = README_FILE.read_text(encoding="utf-8").partition(start)
    _, _, after = rest.partition(end)
    summary = report.split("## Answers to look at")[0].split("\n", 2)[2]
    summary = summary.replace("## Document search", "**Document search.**").strip()
    README_FILE.write_text(f"{before}{start}{summary}\n{end}{after}", encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Measure the assistant with 50 questions.")
    parser.add_argument("--fresh", action="store_true", help="delete old results first")
    parser.add_argument("--report", action="store_true", help="only rewrite the report")
    args = parser.parse_args()

    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    data = {"results": []}
    if RESULTS_FILE.exists() and not args.fresh:
        data = json.loads(RESULTS_FILE.read_text(encoding="utf-8"))

    def save() -> None:
        RESULTS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        if data["results"]:
            report = write_report(data, len(questions))
            REPORT_FILE.write_text(report, encoding="utf-8")
            if len(data["results"]) == len(questions):  # Never publish a partial score.
                update_readme(report)

    if args.report:
        save()
        return 0

    try:
        settings = load_settings()
        agent = create_agent(settings)
        if data["results"] and data["model"] != settings.llm_model:
            print(f"Old results belong to {data['model']}. Use --fresh for {settings.llm_model}.")
            return 1
        if not agent.documents.uses_embeddings:
            print("Run first: python scripts/build_index.py")
            return 1
        data.update(model=settings.llm_model, date=date.today().isoformat())
        done = {result["id"] for result in data["results"]}
        for question in questions:
            if question["id"] in done:
                continue
            started = time.monotonic()
            result = evaluate(agent, question)
            data["results"].append(result)
            save()
            mark = "OK   " if result["correct"] else "WRONG"
            print(f"{mark} {question['id']:>2}/{len(questions)} {question['question']}")
            pause = result["model_calls"] * SECONDS_PER_CALL - (time.monotonic() - started)
            time.sleep(max(0, pause))

        words_only = DocumentSearch(read_documents(DOCUMENTS_FOLDER))
        data["search"] = {"Words only (BM25)": search_quality(questions, words_only),
                          "Words and meaning": search_quality(questions, agent.documents)}
        save()
    except (MissingSettingError, LLMError) as error:
        print(f"\n{error}\nFinished questions are saved. Run the same command again to continue.")
        return 1
    except psycopg.OperationalError as error:
        print(f"Database connection failed: {str(error).strip()[:200]}")
        return 1
    print(f"\nCorrect: {share(data['results'], 'correct')}. Report: evaluation/results.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
