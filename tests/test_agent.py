"""The agent loop with a scripted model, so tests are free and repeatable."""

import psycopg
import pytest

from bank_assistant.agent import (
    MAX_STEPS, Agent, check_citations, find_unsupported_numbers, parse_number,
)
from bank_assistant.doc_tool import Chunk
from bank_assistant.llm import Reply, ToolCall
from bank_assistant.prompts import FIXED_REPLIES, NO_INFORMATION, build_instructions
from bank_assistant.sql_tool import QueryResult

FEES = Chunk("Ücret Tarifesi", 2, "5. Kart ücretleri", "Kayıp kart yenileme 250 TL")
OTHER = Chunk("Kart Koşulları", 1, "4. Kayıp kart", "Yeni kart 3 iş günü içinde gönderilir")
COUNT = QueryResult(["adet"], [(12500,)], False)


class FakeModel:
    """Plays back replies and records what the agent sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.modes, self.results, self.history = [], [], None

    def start(self, instructions, tools, history, question):
        self.history = history
        return self

    def next(self, mode):
        self.modes.append(mode)
        return self.replies.pop(0)

    def add_results(self, results):
        self.results += [text for _, text in results]


class FakeDatabase:
    def __init__(self, *results):
        self.results, self.queries = list(results), []

    def describe(self):
        return "TABLO musteriler"

    def run(self, safe_sql):
        self.queries.append(safe_sql)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class FakeDocuments:
    def __init__(self, *chunks):
        self.chunks = list(chunks)

    def search(self, query):
        return self.chunks


def sql(text="SELECT count(*) AS adet FROM musteriler"):
    return Reply(calls=[ToolCall("sql_calistir", {"yorum": "yorum", "sql": text})])


def search(text="kayıp kart"):
    return Reply(calls=[ToolCall("belge_ara", {"arama_metni": text})])


def ask(model, database=None, documents=None, **options):
    return Agent(model, database or FakeDatabase(), documents or FakeDocuments()).ask("Soru?", **options)


def test_number_question_uses_the_database():
    model = FakeModel(sql(), Reply("Toplam 12.500 müşteri var."))
    answer = ask(model, FakeDatabase(COUNT))
    assert answer.tools == {"sql"}
    assert answer.last_success.result is COUNT
    assert "12.500" in model.results[0]
    assert answer.unsupported_numbers == []


def test_rule_question_shows_document_and_page():
    model = FakeModel(search(), Reply("Ücret 250 TL'dir [1]."))
    answer = ask(model, documents=FakeDocuments(FEES, OTHER))
    assert answer.tools == {"belge"}
    assert [(n, c.document, c.page) for n, c in answer.sources] == [(1, "Ücret Tarifesi", 2)]


def test_both_tools_in_one_question():
    model = FakeModel(search(), sql(), Reply("Toplam 12.500 TL [1]."))
    answer = ask(model, FakeDatabase(COUNT), FakeDocuments(FEES))
    assert answer.tools == {"sql", "belge"}
    assert answer.model_calls == 3


def test_first_step_must_use_a_tool():
    model = FakeModel(sql(), Reply("Cevap"))
    ask(model, FakeDatabase(COUNT))
    assert model.modes == ["ANY", "AUTO"]


def test_loop_always_ends():
    model = FakeModel(*[search()] * (MAX_STEPS - 1), Reply("Son cevap"))
    assert ask(model, documents=FakeDocuments(FEES)).text == "Son cevap"
    assert model.modes[-1] == "NONE"


@pytest.mark.parametrize("reason", FIXED_REPLIES)
def test_messages_without_a_question_get_a_fixed_reply(reason):
    model = FakeModel(Reply(calls=[ToolCall("arac_gerekmiyor", {"neden": reason})]))
    answer = ask(model)
    assert answer.text == FIXED_REPLIES[reason]
    assert answer.model_calls == 1


def test_unsafe_sql_never_reaches_the_database():
    model, database = FakeModel(sql("DELETE FROM musteriler"), Reply("Yapamam")), FakeDatabase()
    answer = ask(model, database)
    assert database.queries == []
    assert "Yalnızca SELECT" in model.results[0] and answer.queries[0].error


def test_model_sees_a_database_error_and_can_correct_it():
    failure = psycopg.errors.UndefinedColumn("column x does not exist")
    model = FakeModel(sql(), sql(), Reply("12.500 müşteri"))
    answer = ask(model, FakeDatabase(failure, COUNT))
    assert "column x does not exist" in model.results[0]
    assert answer.last_success.result is COUNT


def test_empty_result_is_told_to_the_model():
    model = FakeModel(sql(), Reply("Kayıt bulunamadı."))
    ask(model, FakeDatabase(QueryResult(["toplam"], [(None,)], False)))
    assert "kayıt yok" in model.results[0]


def test_made_up_number_is_reported():
    model = FakeModel(sql(), Reply("Toplam 13.700 müşteri var."))
    assert ask(model, FakeDatabase(COUNT)).unsupported_numbers == ["13.700"]


def test_missing_information_has_no_number_warning():
    model = FakeModel(search(), Reply(f"{NO_INFORMATION} 2030 yılı verisi yok."))
    assert ask(model, documents=FakeDocuments(FEES)).unsupported_numbers == []


def test_citation_of_a_section_that_was_not_found_is_removed():
    assert check_citations("Ücret 250 TL [1][7].", 2) == ("Ücret 250 TL [1].", [1])
    assert check_citations("Süre 3 gün [2, 1].", 2) == ("Süre 3 gün [2] [1].", [1, 2])


@pytest.mark.parametrize("text, value", [
    ("2.518.408,79", 2518408.79), ("250", 250), ("3,75", 3.75), ("1.500", 1500),
    ("2518408.79", 2518408.79), ("09:05", "09:05"),
])
def test_numbers_are_read_in_both_notations(text, value):
    assert parse_number(text) == value


def test_dates_in_an_answer_are_supported_by_the_query():
    assert find_unsupported_numbers("1 Kasım 2026'da 26 kişi", ["tarih >= '2026-11-01'", "26"]) == []


def test_only_recent_history_is_sent():
    model = FakeModel(sql(), Reply("Cevap"))
    ask(model, FakeDatabase(COUNT), history=[(str(n), "c") for n in range(9)])
    assert [question for question, _ in model.history] == ["6", "7", "8"]


@pytest.mark.parametrize("question", ["   ", "x" * 501])
def test_blank_and_very_long_questions_cost_nothing(question):
    model = FakeModel()
    Agent(model, FakeDatabase(), FakeDocuments()).ask(question)
    assert model.modes == []


def test_last_month_is_november_2026():
    text = build_instructions("TABLO")
    assert "Bugün 2026-12-31" in text
    assert "Geçen ay: 2026-11-01 ile 2026-12-01 arası" in text
