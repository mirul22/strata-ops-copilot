import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

FILE_NAME = re.compile(
    r"(mer|cem|ser)-(house-rules|by-laws|facility-rules|agm-\d{4})\.pdf"
)
DATE_LINE = re.compile(r"^Date: (\d{4}-\d{2}-\d{2})$", re.MULTILINE)
DOC_TYPES = {
    "house-rules": "house_rules",
    "by-laws": "by_laws",
    "facility-rules": "facility_rules",
}


@dataclass(frozen=True)
class DocMeta:
    file: str
    building: str
    doc_type: str
    date: str


@dataclass(frozen=True)
class Page:
    number: int
    text: str


def read_pages(path: Path) -> list[Page]:
    reader = PdfReader(path)
    return [Page(n, page.extract_text()) for n, page in enumerate(reader.pages, 1)]


def doc_meta(path: Path, pages: list[Page]) -> DocMeta:
    """Building and type come from the file name, the date from the PDF text."""
    match = FILE_NAME.fullmatch(path.name)
    if not match:
        raise ValueError(f"{path.name} does not follow the document file naming")
    building, kind = match.groups()
    date = DATE_LINE.search(pages[0].text) if pages else None
    return DocMeta(
        file=path.name,
        building=building.upper(),
        doc_type=DOC_TYPES.get(kind, "agm_minutes"),
        date=date.group(1) if date else "",
    )
