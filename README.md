# Digital Bank Assistant

**[Open the live demo](https://digital-bank-assistant.streamlit.app/)**. It needs no setup or account. Questions are in Turkish, and the page has examples to click. The first answer can take about 20 seconds. If nobody has used the demo for 12 hours, the page shows a button to wake it up.

An AI assistant that answers Turkish questions about a fictional digital bank. For each question it decides whether to query a PostgreSQL database, search the bank's PDF documents, or do both. Every answer shows the SQL that ran and the document pages it used.

| Database question | Question that needs a document and the database |
|---|---|
| ![The assistant names the top spending category and shows a bar chart](docs/images/database-question.png) | ![The assistant calculates the fees and shows the cited section of the fee document](docs/images/document-question.png) |

| Question | What the assistant does |
|---|---|
| *Geçen ay kartla en çok hangi kategoride harcama yapıldı?* (Which category had the most card spending last month?) | Writes and runs SQL, draws a chart |
| *Kayıp kartın yenilenmesi ücretli mi?* (Is there a fee to replace a lost card?) | Searches the documents, cites the page |
| *Geçen ay kayıp kart yenilemelerinden ne kadar ücret alındı?* (How much did lost card replacements bring in last month?) | Finds the fee in a document, then counts and multiplies in SQL |
| *Bankanın kaç çalışanı var?* (How many employees does the bank have?) | Says that it does not have this information |

The bank, its customers and its documents are synthetic. No real company or personal data is used.

## How it works

```mermaid
flowchart LR
    U[Streamlit chat] <--> A[Agent loop]
    A <--> M[Gemini 3.5 Flash-Lite]
    A --> V[SQL check<br/>sqlglot]
    V --> D[(PostgreSQL<br/>read-only user)]
    A --> S[Hybrid search<br/>BM25 + embeddings]
    S --> P[4 PDF documents<br/>55 sections]
```

1. The model receives the question, the table descriptions and the tool list. In the first step it must choose a tool, so it cannot answer from memory.
2. The code runs the tool and returns the result. The model may use another tool, with at most six model requests per question.
3. The model writes the answer. The code checks its citations and looks up every number of the answer in the tool results.

### Design decisions

- **The database enforces read-only access.** The app connects as a PostgreSQL user that has only `SELECT` permission. Prompt rules are not a security boundary.
- **Generated SQL is untrusted input.** sqlglot parses it. Only one `SELECT` on the four bank tables passes, functions sqlglot does not recognize are refused, results stop at 100 rows and queries at 5 seconds.
- **The model does no arithmetic.** Totals and multiplications happen in SQL.
- **Citations come from code.** The model writes a section number; the document name and page come from the section record. Citations of sections that were not retrieved are removed.
- **No vector database.** Comparing 55 vectors with NumPy takes well under a millisecond.
- **No agent framework.** The loop with two tools is about 100 lines and easy to test with a scripted model.
- **A fixed "today".** The data ends on 31 December 2026 and the assistant treats that day as today, so "last month" always has the same answer.

## Evaluation

`scripts/evaluate.py` asks 50 questions: 20 for the database, 14 for the documents, 8 that need both and 8 that have no answer in the data. Hand-written SQL gives the correct numbers. The script grades the answer, the choice of tools and the cited section, and writes [`evaluation/results.md`](evaluation/results.md).

<!-- results:start -->
Model: `gemini-3.5-flash-lite`. Date: 2027-01-01. Questions asked: 50 of 50.

| Question type | Correct answer | Right tools | Right source cited |
|---|---|---|---|
| Database | 18/20 | 20/20 | - |
| Documents | 12/14 | 14/14 | 14/14 |
| Both | 8/8 | 8/8 | 8/8 |
| No answer | 7/8 | - | - |
| **Total** | **45/50** | 42/42 | 22/22 |

Model requests per question: 2.2 on average. Median response time: 2.6 seconds.

**Document search.**

Is the section with the answer first, and is it among the five sections the model reads?

| Method | First | In the first five |
|---|---|---|
| Words only (BM25) | 14/22 | 18/22 |
| Words and meaning | 16/22 | 20/22 |
<!-- results:end -->

### Error analysis

The table shows the automatic score, unchanged. All 50 answers were also reviewed one by one.

| Questions | What happened | Cause |
|---|---|---|
| 10, 15 | Wrong numbers. The model counted only active credit cards and left out 4 blocked ones, although question 10 asks about all cards. | Model: it added a filter nobody asked for. Question 15 is also ambiguous. |
| 22, 27 | Correct answers, marked wrong | Grader: it did not know the word forms *ödememektedir* and *taksitlendirilememektedir* |
| 45 | Correctly said that the documents hold no such information, marked wrong | Model: it did not use the required sentence "Bu bilgi elimde yok" |

So 48 of 50 answers were right in content. Two more findings do not show in the score:

- In question 36 the model multiplied 161 cards by the fee itself instead of using SQL. The result was right, and the number check flagged it as intended.
- In question 44 (*Genel müdürün adı ne?*, the name of the general manager) it replied that it only answers questions about the bank. It should have searched and said that the information is missing. The grader accepts both.

All 22 answers that needed a document cited the right section, although searching with the original question finds it only 20 times. The agent rewrites the question into search words first, which helps.

## Limits

- The data is synthetic and tidy. Results on real bank data would differ.
- The questions, documents and prompts were made together, so the evaluation is easier than real use. With 50 questions, one answer changes the score by 2 points.
- Grading is automatic. It checks that the expected values are in the answer, not that every sentence is right.
- SQL can run without errors and still answer a different question. That is why the interface shows the query and how the model understood the question.
- There is no login. A version for customers would need row-level permissions.
- The free Gemini plan limits requests, so the demo limits questions per visitor and per day. On this plan Google may use the requests to improve its products.

## Run it yourself

You only need this to run the code on your own computer. The live demo already has its own database. Its password is not in this repository, so a local copy needs a database of its own; `create_database.py` fills it with the same data.

Requires Python 3.11 or newer and a PostgreSQL 15+ database, for example a free [Neon](https://neon.com) project.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

On macOS or Linux, use `source .venv/bin/activate` and `cp` instead.

Put a free [Gemini API key](https://aistudio.google.com/apikey) and the owner connection string of your database into `.env`. Then:

```powershell
python scripts/create_database.py
python scripts/check_setup.py --live
streamlit run app.py
```

`create_database.py` rebuilds only the `bank` schema, creates the read-only user and writes its connection string to `.env`.

| Command | Purpose |
|---|---|
| `python scripts/ask.py "Kaç müşterimiz var?"` | Ask in the terminal |
| `python scripts/evaluate.py` | Run the 50 questions, about 15 minutes on the free plan |
| `python scripts/create_documents.py` | Rebuild the PDFs from `data/documents_source` |
| `python scripts/build_index.py` | Rebuild the embeddings after a document changes |
| `pytest` | Run the tests; no model requests are made |

## Project structure

```
app.py                   Streamlit interface
bank_assistant/
  agent.py               Tool loop, citation and number checks
  prompts.py             Instructions and tool descriptions
  llm.py                 The only file that talks to Gemini
  sql_tool.py            SQL validation, execution, table descriptions
  doc_tool.py            PDF reading, BM25, embeddings, rank fusion
  charts.py              Decides when a result becomes a chart
  config.py              Settings and secrets
data/                    Table definitions, PDFs, search index
evaluation/              50 questions and the results
scripts/                 Setup, data generation, evaluation
tests/                   Unit and database tests
```

The documents use the Fira Sans font (SIL Open Font License, `data/fonts/OFL.txt`).
