"""PDF'leri sayfa numarası korunmuş, temiz metne çevirir."""

import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import pymupdf

from .models import DocumentHeader, ParsedDocument, ParsedPage
from .textnorm import clean_text, join_hyphenated_lines, unreadable_ratio, words

# Ayrıştırma çıktısını değiştiren her düzenlemede artırılır; belgeler yeniden işlenir.
PARSER_VERSION = 3

MIN_TEXT_CHARS = 50
MAX_UNREADABLE_RATIO = 0.05
MIN_TABLE_DRAWINGS = 6
EDGE_LINES = 3
EDGE_REPEAT_RATIO = 0.5

HEADER_FIELDS = {
    "senate_decision_no": r"Senato Karar No",
    "first_published": r"İlk Yay[ıi]n Tarihi",
    "revision_date": r"Revizyon Tarihi",
    "revision_no": r"Revizyon No",
}
HEADER_LINE = re.compile(
    rf"^(?:{'|'.join(HEADER_FIELDS.values())}|Sayfa)\s*:.*$", re.MULTILINE | re.IGNORECASE
)
PAGE_NUMBER = re.compile(r"^(?:Sayfa\s*:?\s*)?\d{1,3}(?:\s*/\s*\d{1,3})?$", re.IGNORECASE)

# Mevzuat yapısını taşıyan satırlar (madde, fıkra, bent, bölüm) tekrar etse bile silinmez.
STRUCTURE_LINE = re.compile(r"^(?:(?:GEÇİCİ\s+|EK\s+)?MADDE\b|\(\d+\)|\w{1,2}\)|.*\bBÖLÜM$)", re.IGNORECASE)


class ParseError(RuntimeError):
    pass


class PdfParser:
    def __init__(self, tessdata_dir: Path, ocr_dpi: int = 300):
        self._tessdata_dir = tessdata_dir
        self._ocr_dpi = ocr_dpi

    def parse(self, path: Path) -> ParsedDocument:
        with pymupdf.open(path) as pdf:
            if pdf.needs_pass:
                raise ParseError(f"{path.name} parola korumalı")
            pages = [self._parse_page(page) for page in pdf]
        header = parse_header(pages[0].text) if pages else DocumentHeader()
        if pages:
            pages[0].text = HEADER_LINE.sub("", pages[0].text).strip()
        remove_running_lines(pages)
        vocabulary = {word for page in pages for word in words(page.text)}
        for page in pages:
            page.text = re.sub(r"\n{3,}", "\n\n", join_hyphenated_lines(page.text, vocabulary)).strip()
        return ParsedDocument(pages, header)

    def _parse_page(self, page: pymupdf.Page) -> ParsedPage:
        raw = page.get_text(sort=True)
        visible = len(re.sub(r"\s", "", raw))
        garbled = unreadable_ratio(clean_text(raw)) > MAX_UNREADABLE_RATIO
        if garbled or (visible < MIN_TEXT_CHARS and page.get_images()):
            text = clean_text(self._ocr(page))
            return ParsedPage(page.number + 1, text, "ocr" if text else "blank", ["ocr"] if text else [])
        if visible == 0:
            return ParsedPage(page.number + 1, "", "blank")
        flags = ["low_text"] if visible < MIN_TEXT_CHARS else []
        return ParsedPage(page.number + 1, clean_text(raw), "text", flags, self._tables(page))

    def _ocr(self, page: pymupdf.Page) -> str:
        if not (self._tessdata_dir / "tur.traineddata").exists():
            raise ParseError(f"OCR dil dosyası yok: {self._tessdata_dir / 'tur.traineddata'}")
        textpage = page.get_textpage_ocr(
            language="tur", dpi=self._ocr_dpi, full=True, tessdata=str(self._tessdata_dir)
        )
        return page.get_text(textpage=textpage, sort=True)

    @staticmethod
    def _tables(page: pymupdf.Page) -> list[str]:
        if len(page.get_drawings()) < MIN_TABLE_DRAWINGS:
            return []
        tables = []
        for table in page.find_tables().tables:
            rows = [[" ".join(clean_text(cell or "").split()) for cell in row] for row in table.extract()]
            rows = [row for row in rows if any(row)]
            is_header_box = any("Senato Karar No" in cell for row in rows for cell in row)
            if len(rows) >= 2 and table.col_count >= 2 and not is_header_box:
                tables.append("\n".join(" | ".join(row) for row in rows))
        return tables


def parse_date(text: str) -> date | None:
    match = re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", text)
    if not match:
        return None
    try:
        return datetime(int(match[3]), int(match[2]), int(match[1])).date()
    except ValueError:
        return None


def parse_header(first_page: str) -> DocumentHeader:
    values: dict[str, str] = {}
    for name, label in HEADER_FIELDS.items():
        match = re.search(rf"{label}[ \t]*:[ \t]*(.*)$", first_page, re.MULTILINE | re.IGNORECASE)
        value = match.group(1).strip() if match else ""
        if re.search(r"\d", value):
            values[name] = value
    return DocumentHeader(
        senate_decision_no=values.get("senate_decision_no"),
        first_published=parse_date(values.get("first_published", "")),
        revision_date=parse_date(values.get("revision_date", "")),
        revision_no=values.get("revision_no"),
    )


def remove_running_lines(pages: list[ParsedPage]) -> None:
    """Sayfa numaralarını ve sayfaların çoğunda tekrar eden üst/alt bilgileri siler."""

    def edges(page: ParsedPage) -> tuple[list[str], list[int]]:
        lines = page.text.split("\n")
        filled = [i for i, line in enumerate(lines) if line.strip()]
        return lines, sorted({*filled[:EDGE_LINES], *filled[-EDGE_LINES:]})

    def key(line: str) -> str:
        return re.sub(r"\d+", "#", line.strip())

    counts = Counter(
        k for page in pages for k in {key(lines[i]) for lines, idx in [edges(page)] for i in idx}
    )
    threshold = max(3, len(pages) * EDGE_REPEAT_RATIO)
    for page in pages:
        lines, idx = edges(page)
        drop = {
            i
            for i in idx
            if PAGE_NUMBER.match(lines[i].strip())
            or (counts[key(lines[i])] >= threshold and not STRUCTURE_LINE.match(lines[i].strip()))
        }
        page.text = "\n".join(line for i, line in enumerate(lines) if i not in drop).strip()
