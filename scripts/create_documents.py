"""Turn data/documents_source/*.md into the bank's PDF documents.

    python scripts/create_documents.py

Run it again after changing BANK_NAME or a source text, then rebuild the search
index with scripts/build_index.py.
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import TableBordersLayout

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from bank_assistant.config import BANK_NAME, DATA_DATE, DOCUMENTS_FOLDER  # noqa: E402

SOURCE_FOLDER = PROJECT_ROOT / "data" / "documents_source"
FONT_FOLDER = PROJECT_ROOT / "data" / "fonts"
INK, MUTED = (23, 50, 58), (75, 99, 106)


class BankDocument(FPDF):
    def __init__(self, title: str):
        super().__init__(format="A4")
        self.title_text = title
        self.add_font("Fira", "", FONT_FOLDER / "FiraSans-Regular.ttf")
        self.add_font("Fira", "B", FONT_FOLDER / "FiraSans-Bold.ttf")
        self.set_margins(22, 20)
        self.set_auto_page_break(True, margin=24)
        self.set_title(f"{BANK_NAME} {title}")
        # A fixed date: the same sources always give the same file.
        self.set_creation_date(datetime(DATA_DATE.year, 1, 1, tzinfo=timezone.utc))

    def footer(self):
        self.set_y(-16)
        self.set_font("Fira", "", 8.5)
        self.set_text_color(*MUTED)
        note = "Kurgusal bir yazılım projesi için üretilmiştir."
        self.cell(0, 5, f"{BANK_NAME} {self.title_text}. {note} Sayfa {self.page_no()}/{{nb}}")

    def cover(self):
        self.set_text_color(*MUTED)
        self.set_font("Fira", "", 11)
        self.cell(0, 6, BANK_NAME, new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(*INK)
        self.set_font("Fira", "B", 24)
        self.cell(0, 13, self.title_text, new_x="LMARGIN", new_y="NEXT")
        self.ln(5)


def write_section(pdf: FPDF, heading: str, blocks: list[str | list[list[str]]]) -> None:
    pdf.set_text_color(*INK)
    pdf.set_font("Fira", "B", 13)
    pdf.multi_cell(0, 7, heading, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_font("Fira", "", 11)
    for block in blocks:
        if isinstance(block, str):
            pdf.multi_cell(0, 6, block, new_x="LMARGIN", new_y="NEXT", align="L")
        else:
            pdf.ln(1)
            with pdf.table(block, borders_layout=TableBordersLayout.HORIZONTAL_LINES,
                           line_height=7, text_align="LEFT"):
                pass
        pdf.ln(2)
    pdf.ln(4)


def parse(source: str) -> tuple[str, list[tuple[str, list]]]:
    """Read the small Markdown subset used by the sources: headings, text, tables."""
    title, sections = "", []
    for line in source.replace("{banka}", BANK_NAME).splitlines():
        if line.startswith("# "):
            title = line[2:]
        elif line.startswith("## "):
            sections.append((line[3:], []))
        elif line.startswith("|"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            blocks = sections[-1][1]
            if not blocks or isinstance(blocks[-1], str):
                blocks.append([])
            blocks[-1].append(cells)
        elif line.strip():
            sections[-1][1].append(line)
    return title, sections


def create(source: Path) -> Path:
    title, sections = parse(source.read_text(encoding="utf-8"))
    pdf = BankDocument(title)
    pdf.add_page()
    pdf.cover()
    for heading, blocks in sections:
        # Keep every section on one page, so that its page number is unambiguous.
        with pdf.offset_rendering() as trial:
            write_section(trial, heading, blocks)
        if trial.page_break_triggered:
            pdf.add_page()
        write_section(pdf, heading, blocks)
    target = DOCUMENTS_FOLDER / f"{source.stem}.pdf"
    pdf.output(target)
    return target


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    DOCUMENTS_FOLDER.mkdir(parents=True, exist_ok=True)
    for source in sorted(SOURCE_FOLDER.glob("*.md")):
        print(f"Created {create(source).name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
