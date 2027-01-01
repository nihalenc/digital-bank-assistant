"""Web interface. Start with: streamlit run app.py"""

from datetime import date

import pandas as pd
import psycopg
import streamlit as st

from bank_assistant.agent import Agent, Answer, create_agent
from bank_assistant.charts import make_chart
from bank_assistant.config import BANK_NAME, DATA_DATE, MissingSettingError, load_settings
from bank_assistant.llm import LLMError
from bank_assistant.sql_tool import format_value

SESSION_LIMIT = 15  # Questions per visitor.
DAILY_LIMIT = 120  # Questions of all visitors, to stay inside the free model quota.

EXAMPLES = [
    "Geçen ay kartla en çok hangi kategoride harcama yapıldı?",
    "Kayıp kartın yenilenmesi ücretli mi?",
    "Geçen ay kayıp veya çalıntı kart yenilemelerinden toplam kaç TL ücret alındı?",
    "2026'da her ay kaç yeni müşteri geldi?",
]


@st.cache_resource(show_spinner="Asistan hazırlanıyor...")
def get_agent() -> Agent:
    return create_agent(load_settings())


@st.cache_resource
def get_usage() -> dict:
    """Shared by all visitors while the app is running."""
    return {"day": None, "count": 0}


def limit_message() -> str | None:
    usage = get_usage()
    if usage["day"] != date.today():
        usage.update(day=date.today(), count=0)
    if len(st.session_state.chat) >= SESSION_LIMIT:
        return f"Bu demoda kişi başına {SESSION_LIMIT} soru sorulabilir. Denediğin için teşekkürler."
    if usage["count"] >= DAILY_LIMIT:
        return "Demonun bugünkü ücretsiz soru hakkı doldu. Yarın tekrar deneyebilirsin."
    return None


def get_answer(question: str) -> Answer:
    # A failed question stays out of the history, so it cannot confuse the next one.
    history = [(old, answer.text) for old, answer, failed in st.session_state.chat if not failed]
    return get_agent().ask(question, history)


def show_answer(answer: Answer, key: str) -> None:
    st.markdown(answer.text.replace("$", r"\$"))
    if answer.unsupported_numbers:
        st.warning(
            f"Cevaptaki {', '.join(answer.unsupported_numbers)} değeri araç sonuçlarında yok. "
            "Aşağıdaki kaynaklardan kontrol et.", icon=":material/warning:")

    query = answer.last_success
    figure = make_chart(query.result) if query else None
    if figure:
        st.caption(query.interpretation)
        st.plotly_chart(figure, key=f"chart-{key}", config={"displayModeBar": False})

    for number, query in enumerate(answer.queries, start=1):
        title = "Çalıştırılan SQL" if not query.error else "Çalışmayan SQL denemesi"
        if len(answer.queries) > 1:
            title += f" ({number}/{len(answer.queries)})"
        with st.expander(title, icon=":material/database:"):
            st.caption(query.interpretation)
            st.code(query.sql, language="sql")
            if query.error:
                st.error(query.error)
            elif query.result:
                rows = [[format_value(value, name) for name, value in
                         zip(query.result.columns, row)] for row in query.result.rows]
                st.dataframe(pd.DataFrame(rows, columns=unique(query.result.columns)),
                             hide_index=True, key=f"table-{key}-{number}")
                if query.result.truncated:
                    st.caption("Yalnızca ilk 100 satır gösteriliyor.")

    for number, chunk in answer.sources:
        with st.expander(f"[{number}] {chunk.document}, sayfa {chunk.page}",
                         icon=":material/description:"):
            st.markdown(f"**{chunk.heading}**")
            st.text(chunk.text)


def unique(names: list[str]) -> list[str]:
    """Data frames need different column names; SQL does not."""
    return [name if names.index(name) == i else f"{name} ({i + 1})" for i, name in enumerate(names)]


def show_sidebar() -> None:
    with st.sidebar:
        st.header(f"{BANK_NAME} asistanı")
        st.markdown(
            "Soruya göre veritabanında sorgu çalıştırır, belgelerde arama yapar ya da ikisini "
            "birlikte kullanır. Kullandığı SQL'i ve belge sayfasını gösterir.")
        st.info(f"Veriler {format_value(DATA_DATE)} tarihinde bitiyor. Asistan bu günü bugün "
                "sayar, yani \"geçen ay\" Kasım 2026'dır.")
        st.markdown("**Veritabanı:** müşteriler, hesaplar, kartlar, işlemler\n\n"
                    "**Belgeler:** ücret tarifesi, kart koşulları, kredi koşulları, "
                    "sık sorulan sorular")
        st.caption("Banka, müşteriler ve belgeler kurgusaldır. Sorular Google Gemini'ye "
                   "gönderilir, kişisel bilgi yazma. Yapay zeka hata yapabilir.")
        if st.session_state.chat and st.button("Sohbeti temizle"):
            # Keep the count: clearing the screen does not give new questions.
            st.session_state.hidden = len(st.session_state.chat)
            st.rerun()


def main() -> None:
    st.set_page_config(page_title=f"{BANK_NAME} asistanı", page_icon=":material/account_balance:")
    st.session_state.setdefault("chat", [])
    st.session_state.setdefault("hidden", 0)
    show_sidebar()

    visible = st.session_state.chat[st.session_state.hidden:]
    chosen = None
    if not visible:
        st.title("Bankaya bir soru sor")
        for example in EXAMPLES:
            if st.button(example, width="stretch"):
                chosen = example
    for index, (question, answer, _) in enumerate(visible):
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            show_answer(answer, str(index))

    blocked = limit_message()
    typed = st.chat_input("Sorunu yaz", max_chars=500, disabled=bool(blocked))
    if blocked:
        st.info(blocked)
        return
    question = typed or chosen
    if not question:
        return

    get_usage()["count"] += 1
    failed = False
    with st.spinner("Araştırıyorum..."):
        try:
            answer = get_answer(question)
        except (LLMError, MissingSettingError) as error:
            answer, failed = Answer(str(error)), True
        except psycopg.Error:
            answer, failed = Answer("Veritabanına şu an ulaşılamıyor. Biraz sonra tekrar dene."), True
    st.session_state.chat.append((question, answer, failed))
    st.rerun()


main()
