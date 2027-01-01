"""Make one embedding per document section and store them in data/document_index.npz.

    python scripts/build_index.py

Run once, and again whenever the PDFs change. The file is committed, so the
published app does not need to repeat this.
"""

import sys
import time
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from bank_assistant.config import (  # noqa: E402
    DOCUMENTS_FOLDER, INDEX_FILE, MissingSettingError, load_settings,
)
from bank_assistant.doc_tool import load_index, read_documents, save_index  # noqa: E402
from bank_assistant.llm import GeminiClient, LLMError, QuotaError  # noqa: E402

PAUSE_SECONDS = 0.7  # Stays under 100 requests per minute.
QUOTA_WAIT_SECONDS = 60


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    chunks = read_documents(DOCUMENTS_FOLDER)
    if load_index(INDEX_FILE, chunks) is not None:
        print("The index is already up to date.")
        return 0
    vectors = []
    try:
        llm = GeminiClient(load_settings())
        for number, chunk in enumerate(chunks, start=1):
            try:
                vector = llm.embed_document(f"{chunk.document}, {chunk.heading}", chunk.text)
            except QuotaError:
                print("Usage limit reached, waiting one minute...")
                time.sleep(QUOTA_WAIT_SECONDS)
                vector = llm.embed_document(f"{chunk.document}, {chunk.heading}", chunk.text)
            vectors.append(vector)
            print(f"{number}/{len(chunks)} {chunk.document}: {chunk.heading}")
            time.sleep(PAUSE_SECONDS)
    except (MissingSettingError, LLMError) as error:
        print(error)
        return 1
    save_index(INDEX_FILE, chunks, np.array(vectors))
    print(f"Saved {INDEX_FILE.name} with {len(vectors)} sections.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
