import random
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from fpdf import FPDF

DISCLAIMER = "Fictional document for a portfolio simulation. Not legal advice."
DOC_TYPES = ("house_rules", "by_laws", "facility_rules", "agm_minutes")
REQUIRED_KEYS = ("title", "building", "doc_type")
DROP_SHARE = 0.08
SWAP_SHARE = 0.6
# Fixed so the same sources always give byte-identical PDFs.
CREATED = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class Document:
    slug: str
    title: str
    building: str
    doc_type: str
    date: str
    planted: tuple[tuple[str, str], ...]
    scan: bool
    body: str


@dataclass(frozen=True)
class DocKeyRow:
    issue_id: str
    building: str
    file: str
    role: str


class DocPdf(FPDF):
    def footer(self) -> None:
        self.set_y(-15)
        self.set_font("Helvetica", size=8)
        self.cell(0, 10, DISCLAIMER, align="C")


def parse_planted(value: str, name: str) -> tuple[tuple[str, str], ...]:
    pairs = []
    for item in value.split(","):
        if not item.strip():
            continue
        parts = item.split()
        if len(parts) != 2:
            raise ValueError(
                f"{name}: planted entry '{item.strip()}' is not 'issue role'"
            )
        pairs.append((parts[0], parts[1]))
    return tuple(pairs)


def load_document(path: Path) -> Document:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    header, separator, body = text.removeprefix("---\n").partition("\n---\n")
    if not text.startswith("---\n") or not separator:
        raise ValueError(f"{path.name} has no front matter")
    fields: dict[str, str] = {}
    for line in header.splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    for key in REQUIRED_KEYS:
        if not fields.get(key):
            raise ValueError(f"{path.name} is missing {key}")
    if fields["doc_type"] not in DOC_TYPES:
        raise ValueError(f"{path.name} has unknown doc_type {fields['doc_type']}")
    return Document(
        slug=path.stem,
        title=fields["title"],
        building=fields["building"],
        doc_type=fields["doc_type"],
        date=fields.get("date", ""),
        planted=parse_planted(fields.get("planted", ""), path.name),
        scan=fields.get("scan", "no") == "yes",
        body=body.strip("\n"),
    )


def degrade_text(text: str, rng: random.Random) -> str:
    """Mimic a poor scan: lost words, l read as 1 and O as 0, broken lines."""
    words = []
    for word in text.split():
        if rng.random() < DROP_SHARE:
            continue
        if rng.random() < SWAP_SHARE:
            word = word.replace("l", "1").replace("O", "0")
        words.append(word)
    lines = []
    start = 0
    while start < len(words):
        length = rng.randint(3, 8)
        lines.append(" ".join(words[start : start + length]))
        start += length
    return "\n".join(lines)


def plain_text(body: str) -> str:
    return "\n".join(
        line.removeprefix("## ").removeprefix("- ") for line in body.splitlines()
    )


def write_block(pdf: FPDF, text: str, style: str, size: int, height: int) -> None:
    pdf.set_font(pdf.font_family, style, size)
    pdf.multi_cell(0, height, text, new_x="LMARGIN", new_y="NEXT")


def render_pdf(doc: Document, path: Path, rng: random.Random) -> None:
    pdf = DocPdf()
    pdf.set_creation_date(CREATED)
    pdf.set_title(doc.title)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    pdf.set_font("Courier" if doc.scan else "Helvetica", size=10)
    write_block(pdf, doc.title, "B", 16, 10)
    write_block(pdf, f"Date: {doc.date or 'not stated'}", "", 10, 6)
    pdf.ln(4)
    if doc.scan:
        write_block(pdf, degrade_text(plain_text(doc.body), rng), "", 10, 5)
    else:
        write_body(pdf, doc.body)
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(path))


def write_body(pdf: FPDF, body: str) -> None:
    for line in body.splitlines():
        if not line.strip():
            pdf.ln(2)
        elif line.startswith("## "):
            pdf.ln(2)
            write_block(pdf, line.removeprefix("## "), "B", 12, 8)
        elif line.startswith("- "):
            pdf.set_x(pdf.l_margin + 5)
            write_block(pdf, line, "", 10, 6)
        else:
            write_block(pdf, line, "", 10, 6)


def generate_documents(
    src_dir: Path, out_dir: Path, rng: random.Random
) -> list[DocKeyRow]:
    keys: list[DocKeyRow] = []
    for path in sorted(src_dir.glob("*.md")):
        doc = load_document(path)
        file = f"{doc.slug}.pdf"
        render_pdf(doc, out_dir / file, rng)
        keys += [
            DocKeyRow(issue, doc.building, file, role) for issue, role in doc.planted
        ]
    return sorted(keys, key=lambda k: (k.issue_id, k.file))
