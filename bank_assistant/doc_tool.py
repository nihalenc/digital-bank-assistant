"""Search in the bank's PDF documents.

Two rankings are combined: BM25 finds the same words, embeddings find the same
meaning. With about fifty sections, comparing against every one of them takes
well under a millisecond, so no vector database is needed.
"""

import hashlib
import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from pypdf import PdfReader

from bank_assistant.config import BANK_NAME, EMBEDDING_MODEL

RESULT_COUNT = 5
STEM_LENGTH = 5
RRF_CONSTANT = 60
SHORT_LINE = 60  # Characters. Wrapped lines of these documents are longer.

HEADING = re.compile(r"^(\d{1,2})\. (.+)$")
STOP_WORDS = frozenset(
    "ve veya ile için bir bu şu o da de mi mı mu mü ne kadar nasıl kaç var yok olarak "
    "en çok ben benim bana sen siz peri bank".split()
)


@dataclass(frozen=True)
class Chunk:
    document: str
    page: int
    heading: str
    text: str

    @property
    def full_text(self) -> str:
        return f"{self.document}. {self.heading}\n{self.text}"


# --- reading the PDFs -------------------------------------------------------------


def read_document(path: Path) -> list[Chunk]:
    """One chunk per numbered section. A section is one rule, so it is never cut."""
    chunks: list[Chunk] = []
    title, heading, lines, start_page, expected = "", None, [], 1, 1

    def close() -> None:
        if heading:
            chunks.append(Chunk(title, start_page, heading, join_lines(lines)))

    for page_number, page in enumerate(PdfReader(path).pages, start=1):
        page_lines = [line.strip() for line in page.extract_text().splitlines() if line.strip()]
        if page_number == 1:
            title = page_lines[1]  # The first line is the bank's name.
        for line in page_lines:
            match = HEADING.match(line)
            # Section numbers must follow each other, so "10. madde" in a text is no heading.
            if match and int(match[1]) == expected:
                close()
                heading, lines, start_page, expected = line, [], page_number, expected + 1
            elif heading and not line.startswith(f"{BANK_NAME} {title}."):  # Skip the footer.
                lines.append(line)
    close()
    return chunks


def join_lines(lines: list[str]) -> str:
    """Join wrapped sentences, but keep short lines apart: they are table rows."""
    text = ""
    for line in lines:
        text += line + ("\n" if len(line) < SHORT_LINE else " ")
    return text.strip()


def read_documents(folder: Path) -> list[Chunk]:
    return [chunk for path in sorted(folder.glob("*.pdf")) for chunk in read_document(path)]


# --- word search --------------------------------------------------------------------


def tokenize(text: str) -> list[str]:
    """Lower-case Turkish words, cut to five letters.

    Turkish adds suffixes to words: kart, kartım, kartımı. Keeping the first five
    letters is a simple stand-in for finding the word stem.
    """
    text = text.replace("İ", "i").replace("I", "ı").lower()
    words = re.findall(r"[a-zçğıöşüâîû]+|\d+(?:[.,]\d+)*", text)
    return [word[:STEM_LENGTH] if word[0].isalpha() else word
            for word in words if word not in STOP_WORDS]


class Bm25:
    """Okapi BM25: rare words count more, repetition and long texts count less."""

    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.counts = [Counter(tokenize(text)) for text in texts]
        self.lengths = [sum(count.values()) for count in self.counts]
        self.average_length = sum(self.lengths) / len(texts)
        containing = Counter(word for count in self.counts for word in count)
        self.weights = {
            word: math.log(1 + (len(texts) - n + 0.5) / (n + 0.5)) for word, n in containing.items()
        }

    def scores(self, query: str) -> np.ndarray:
        words = set(tokenize(query))
        result = np.zeros(len(self.counts))
        for index, (count, length) in enumerate(zip(self.counts, self.lengths)):
            norm = self.k1 * (1 - self.b + self.b * length / self.average_length)
            result[index] = sum(
                self.weights[word] * count[word] * (self.k1 + 1) / (count[word] + norm)
                for word in words if count[word]
            )
        return result


# --- meaning search: vectors made once by scripts/build_index.py ----------------------


def fingerprint(chunks: list[Chunk]) -> str:
    """Changes when a document or the embedding model changes, so an old index is noticed."""
    content = EMBEDDING_MODEL + "\0".join(chunk.full_text for chunk in chunks)
    return hashlib.sha256(content.encode()).hexdigest()


def save_index(path: Path, chunks: list[Chunk], vectors: np.ndarray) -> None:
    np.savez_compressed(path, vectors=vectors.astype(np.float32), fingerprint=fingerprint(chunks))


def load_index(path: Path, chunks: list[Chunk]) -> np.ndarray | None:
    """Return the vectors, or None when the index is missing or out of date."""
    if not path.exists():
        return None
    with np.load(path) as data:
        if str(data["fingerprint"]) != fingerprint(chunks):
            return None
        return data["vectors"]


def normalize(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.linalg.norm(vectors, axis=-1, keepdims=True)


# --- both together --------------------------------------------------------------------


class DocumentSearch:
    def __init__(self, chunks: list[Chunk], vectors: np.ndarray | None = None,
                 embed_query: Callable[[str], list[float] | None] | None = None):
        self.chunks = chunks
        self.bm25 = Bm25([chunk.full_text for chunk in chunks])
        self.vectors = normalize(vectors) if vectors is not None else None
        self.embed_query = embed_query

    @property
    def uses_embeddings(self) -> bool:
        return self.vectors is not None and self.embed_query is not None

    def search(self, query: str, count: int = RESULT_COUNT) -> list[Chunk]:
        word_scores = self.bm25.scores(query)
        # Sections that share no word with the query get no place in the word ranking.
        rankings = [[i for i in np.argsort(-word_scores, kind="stable") if word_scores[i] > 0]]
        vector = self.embed_query(query) if self.uses_embeddings else None
        if vector is not None:
            similarity = self.vectors @ normalize(np.array(vector))
            rankings.append(list(np.argsort(-similarity, kind="stable")))
        return [self.chunks[i] for i in fuse(rankings)[:count]]


def fuse(rankings: list[list[int]]) -> list[int]:
    """Reciprocal rank fusion: add 1 / (60 + rank) from every list.

    BM25 scores and cosine similarities have different scales and cannot be added.
    Ranks can.
    """
    totals: dict[int, float] = {}
    for ranking in rankings:
        for rank, index in enumerate(ranking, start=1):
            totals[index] = totals.get(index, 0) + 1 / (RRF_CONSTANT + rank)
    return sorted(totals, key=lambda index: -totals[index])
