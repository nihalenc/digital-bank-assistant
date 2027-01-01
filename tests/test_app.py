"""Runs the real page with a fake agent, without a browser."""

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import bank_assistant.agent
from bank_assistant.agent import Answer, Query
from bank_assistant.config import PROJECT_ROOT
from bank_assistant.doc_tool import Chunk
from bank_assistant.llm import QuotaError
from bank_assistant.sql_tool import QueryResult

FEES = Chunk("Ücret Tarifesi", 2, "5. Kart ücretleri", "Kayıp kart yenileme 250 TL")
ROWS = QueryResult(["kategori", "toplam"], [("Market", 5), ("Giyim", 3)], False)


class FakeAgent:
    def __init__(self):
        self.histories = []
        self.error = None

    def ask(self, question, history=()):
        self.histories.append(list(history))
        if self.error:
            raise self.error
        return Answer("Cevap metni [1]", [Query("Yorum", "SELECT 1", ROWS)], [FEES], [1], ["99"])


@pytest.fixture
def agent(monkeypatch):
    st.cache_resource.clear()
    fake = FakeAgent()
    monkeypatch.setattr(bank_assistant.agent, "create_agent", lambda settings: fake)
    yield fake
    st.cache_resource.clear()


def open_page():
    return AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=20).run()


def test_answer_shows_sql_source_and_warning(agent):
    page = open_page()
    page.chat_input[0].set_value("Soru?").run()
    assert not page.exception
    assert page.code[0].value == "SELECT 1"
    assert any("Ücret Tarifesi, sayfa 2" in item.label for item in page.expander)
    assert "99" in page.warning[0].value


def test_example_button_asks_its_question(agent):
    page = open_page()
    page.button[0].click().run()
    assert page.chat_message[0].markdown[0].value == page.session_state.chat[0][0]


def test_quota_error_is_shown_and_left_out_of_the_history(agent):
    page = open_page()
    agent.error = QuotaError("Sınır doldu")
    page.chat_input[0].set_value("Bir").run()
    assert "Sınır doldu" in page.chat_message[1].markdown[0].value
    agent.error = None
    page.chat_input[0].set_value("İki").run()
    page.chat_input[0].set_value("Üç").run()
    assert agent.histories[-1] == [("İki", "Cevap metni [1]")]


def test_visitor_limit_survives_clearing_the_chat(agent):
    page = open_page()
    for number in range(15):
        page.chat_input[0].set_value(f"Soru {number}").run()
    assert page.chat_input[0].disabled
    page.button[0].click().run()
    assert page.chat_input[0].disabled and len(agent.histories) == 15
