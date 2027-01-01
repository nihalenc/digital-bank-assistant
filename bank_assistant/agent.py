"""The agent: the model picks a tool, the code runs it, until there is an answer."""

import re
from dataclasses import dataclass, field

import psycopg

from bank_assistant.config import DOCUMENTS_FOLDER, INDEX_FILE, SQL_MAX_ROWS, Settings
from bank_assistant.doc_tool import Chunk, DocumentSearch, load_index, read_documents
from bank_assistant.llm import GeminiClient, LLMError, ToolCall
from bank_assistant.prompts import (
    FIXED_REPLIES, NO_INFORMATION, NO_TOOL_NEEDED, RUN_SQL, SEARCH_DOCUMENTS, TOOLS,
    build_instructions,
)
from bank_assistant.sql_tool import Database, QueryResult, SqlRejected, format_rows, validate_sql

MAX_STEPS = 6  # Requests to the model per question.
MAX_QUESTION_LENGTH = 500
HISTORY_LENGTH = 3

CITATION = re.compile(r"\s*\[(\d+(?:\s*,\s*\d+)*)\]")
NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")


@dataclass(frozen=True)
class Query:
    interpretation: str
    sql: str
    result: QueryResult | None = None
    error: str = ""


@dataclass
class Answer:
    text: str = ""
    queries: list[Query] = field(default_factory=list)
    found: list[Chunk] = field(default_factory=list)  # Everything the searches returned.
    cited: list[int] = field(default_factory=list)  # Numbers of the sections used, from 1.
    unsupported_numbers: list[str] = field(default_factory=list)
    model_calls: int = 0

    @property
    def sources(self) -> list[tuple[int, Chunk]]:
        return [(number, self.found[number - 1]) for number in self.cited]

    @property
    def last_success(self) -> Query | None:
        return next((query for query in reversed(self.queries) if query.result), None)

    @property
    def tools(self) -> set[str]:
        return ({"sql"} if self.queries else set()) | ({"belge"} if self.found else set())


class Agent:
    def __init__(self, llm, database, documents):
        self.llm = llm
        self.database = database
        self.documents = documents

    def ask(self, question: str, history: list[tuple[str, str]] = ()) -> Answer:
        question = question.strip()
        if not question:
            return Answer("Bir soru yazmalısın.")
        if len(question) > MAX_QUESTION_LENGTH:
            return Answer(f"Soru en fazla {MAX_QUESTION_LENGTH} karakter olabilir.")

        answer = Answer()
        evidence = [question]  # Every text the answer may take a number from.
        conversation = self.llm.start(
            build_instructions(self.database.describe()), TOOLS,
            list(history)[-HISTORY_LENGTH:], question,
        )
        for step in range(MAX_STEPS):
            # First step: a tool is mandatory, so the model cannot answer from memory.
            # Last step: tools are closed, so the loop always ends with a text.
            mode = "ANY" if step == 0 else "NONE" if step == MAX_STEPS - 1 else "AUTO"
            reply = conversation.next(mode)
            answer.model_calls += 1
            if not reply.calls:
                return self._finish(answer, reply.text, evidence)
            results = []
            for call in reply.calls:
                if call.name == NO_TOOL_NEEDED.name:
                    if not answer.tools:
                        answer.text = FIXED_REPLIES.get(
                            call.arguments.get("neden"), FIXED_REPLIES["konu_disi"])
                        return answer
                    results.append((call, "Tamam. Şimdi cevabı yaz."))
                    continue
                output = self._run(call, answer)
                evidence.append(output)
                results.append((call, output))
            conversation.add_results(results)
        return self._finish(answer, "", evidence)

    def _run(self, call: ToolCall, answer: Answer) -> str:
        if call.name == RUN_SQL.name:
            return self._run_sql(call.arguments, answer)
        if call.name == SEARCH_DOCUMENTS.name:
            return self._search(call.arguments, answer)
        return f"'{call.name}' adında bir araç yok."

    def _run_sql(self, arguments: dict, answer: Answer) -> str:
        interpretation, sql = arguments.get("yorum", ""), arguments.get("sql", "")
        try:
            sql = validate_sql(sql)
            result = self.database.run(sql)
        except (SqlRejected, psycopg.errors.QueryCanceled, psycopg.ProgrammingError,
                psycopg.DataError) as error:
            # The model reads its own mistake in the next step and can correct it.
            answer.queries.append(Query(interpretation, sql, error=str(error)))
            return f"Sorgu çalışmadı: {error}"
        answer.queries.append(Query(interpretation, sql, result))
        if result.is_empty:
            return "Sorgu çalıştı ama bu koşullara uyan kayıt yok."
        note = f"\n(Yalnızca ilk {SQL_MAX_ROWS} satır gösteriliyor.)" if result.truncated else ""
        return format_rows(result) + note

    def _search(self, arguments: dict, answer: Answer) -> str:
        chunks = self.documents.search(arguments.get("arama_metni", ""))
        if not chunks:
            return "Belgelerde ilgili bir bölüm bulunamadı."
        lines = []
        for chunk in chunks:
            if chunk not in answer.found:
                answer.found.append(chunk)
            number = answer.found.index(chunk) + 1
            lines.append(f"[{number}] {chunk.full_text}")
        return "\n\n".join(lines)

    @staticmethod
    def _finish(answer: Answer, text: str, evidence: list[str]) -> Answer:
        if not text:
            answer.text = "Bu soruya bir cevap oluşturamadım. Soruyu farklı sorabilirsin."
            return answer
        answer.text, answer.cited = check_citations(text, len(answer.found))
        if not answer.text.startswith(NO_INFORMATION):
            evidence += [query.sql for query in answer.queries]
            answer.unsupported_numbers = find_unsupported_numbers(answer.text, evidence)
        return answer


def check_citations(text: str, available: int) -> tuple[str, list[int]]:
    """Keep only citations of sections that were really found."""
    cited: list[int] = []

    def keep_valid(match: re.Match) -> str:
        numbers = [int(n) for n in match[1].split(",") if 1 <= int(n) <= available]
        cited.extend(n for n in numbers if n not in cited)
        return "".join(f" [{n}]" for n in numbers)

    return CITATION.sub(keep_valid, text).strip(), sorted(cited)


def parse_number(text: str) -> float | str:
    """Read 2.518.408,79 and 2518408.79 as the same number."""
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", text):
        text = text.replace(".", "")
    try:
        return float(text.replace(",", "."))
    except ValueError:  # Such as 09:05 or 31.12.2026.
        return text


def find_unsupported_numbers(answer: str, evidence: list[str]) -> list[str]:
    """Numbers in the answer that appear in no tool result: a sign of a made-up value."""
    known = set()
    for text in evidence:
        for number in NUMBER.findall(CITATION.sub("", text)):
            value = parse_number(number)
            known.add(value)
            if isinstance(value, str):  # The day, month and year of a date.
                known.update(parse_number(part) for part in re.split(r"[.,:]", number))
    answer = CITATION.sub("", answer)
    return [n for n in dict.fromkeys(NUMBER.findall(answer)) if parse_number(n) not in known]


def create_agent(settings: Settings) -> Agent:
    llm = GeminiClient(settings)
    chunks = read_documents(DOCUMENTS_FOLDER)

    def embed_query(query: str) -> list[float] | None:
        try:
            return llm.embed_query(query)
        except LLMError:
            return None  # Word search still works without the embedding.

    documents = DocumentSearch(chunks, load_index(INDEX_FILE, chunks), embed_query)
    return Agent(llm, Database(settings.require_database_url()), documents)
