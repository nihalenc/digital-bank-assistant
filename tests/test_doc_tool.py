import numpy as np
import pytest

from bank_assistant.config import DOCUMENTS_FOLDER
from bank_assistant.doc_tool import (
    DocumentSearch, fuse, load_index, read_documents, save_index, tokenize,
)


@pytest.fixture(scope="module")
def chunks():
    return read_documents(DOCUMENTS_FOLDER)


def find(chunks, document, start):
    return next(c for c in chunks if c.document == document and c.heading.startswith(start))


def test_every_section_of_the_four_documents_is_read(chunks):
    counts = {}
    for chunk in chunks:
        counts[chunk.document] = counts.get(chunk.document, 0) + 1
    assert counts == {"Kart Koşulları": 14, "Kredi Koşulları": 13,
                      "Sık Sorulan Sorular": 18, "Ücret Tarifesi": 10}


def test_section_knows_its_page_and_keeps_table_rows_apart(chunks):
    fees = find(chunks, "Ücret Tarifesi", "5.")
    assert fees.page == 2
    assert "Kayıp veya çalıntı kart yenileme 250 TL" in fees.text.splitlines()


def test_footer_is_not_part_of_the_text(chunks):
    assert not any("Kurgusal bir yazılım projesi" in chunk.text for chunk in chunks)


def test_turkish_letters_and_suffixes():
    assert tokenize("KARTIMI KIRDIM") == ["kartı", "kırdı"]
    assert tokenize("İptal") == tokenize("iptali") == ["iptal"]


def test_word_search_finds_the_fee_section(chunks):
    results = DocumentSearch(chunks).search("kayıp kart yenileme ücreti")
    assert find(chunks, "Ücret Tarifesi", "5.") in results[:2]


def test_word_search_returns_nothing_without_a_common_word(chunks):
    assert DocumentSearch(chunks).search("xyzxyz") == []


def test_fusion_prefers_what_both_rankings_like():
    assert fuse([[1, 2, 3], [4, 2, 5]])[0] == 2


def test_meaning_search_adds_a_section_without_common_words(chunks):
    target = 7
    vectors = np.eye(len(chunks))
    search = DocumentSearch(chunks, vectors, lambda _: vectors[target])
    assert search.search("xyzxyz")[0] is chunks[target]


def test_search_continues_with_words_when_the_embedding_fails(chunks):
    search = DocumentSearch(chunks, np.eye(len(chunks)), lambda _: None)
    assert search.search("nakit avans") == DocumentSearch(chunks).search("nakit avans")


def test_old_index_is_not_used_after_a_document_changes(chunks, tmp_path):
    path = tmp_path / "index.npz"
    save_index(path, chunks, np.eye(len(chunks)))
    assert load_index(path, chunks) is not None
    assert load_index(path, chunks[1:]) is None
    assert load_index(tmp_path / "none.npz", chunks) is None
