"""Mevzuat metnini madde, fıkra ve bent sınırlarına uyarak parçalar.

Temel birim maddedir. Sığmayan madde önce fıkra, sonra bent, en son cümle sınırından bölünür.
Her parça hangi maddeden ve hangi sayfadan geldiğini bilir; kaynak gösterimi buna dayanır.
"""

import re
import uuid
from dataclasses import dataclass, field

from ingestion.models import ParsedPage
from ingestion.textnorm import turkish_lower

# Parça içeriğini değiştiren her düzenlemede artırılır; indeks yeniden kurulur.
CHUNKER_VERSION = 3

TARGET_CHARS = 1400
MAX_CHARS = 1800
MIN_TAIL_CHARS = 200
MAX_LEAD_CHARS = 300
MIN_PREAMBLE_CHARS = 200
MIN_TABLE_CHARS = 120
MIN_ARTICLES = 3  # daha azı, başka bir mevzuattan alıntıdır

_DASH = r"[-–—−‐‑]"
_UPPER = "A-ZÇĞİÖŞÜÂÎÛ"
SPLIT_ARTICLE = re.compile(rf"\bMADDE[ \t]*\n[ \t]*(?=\d+[ \t]*{_DASH})")
# Tırnakla başlayan madde, değişiklik metninin alıntıladığı başka bir belgeye aittir; eşleşmemeli.
ARTICLE = re.compile(
    rf"^[^\w“”\"„'‘]{{0,2}}(?P<prefix>GEÇİCİ|Geçici|EK|Ek)?\s*(?:MADDE|Madde)\s*(?P<number>\d+)(?P<suffix>/[A-Z])?"
    rf"\s*(?:{_DASH}|[.:]|(?=\())\s*(?P<rest>.*)$"
)
INLINE_TITLE = re.compile(
    r"^\((?P<title>(?!Değişik|Ek[:;]|Mülga|DEĞİŞİK)[^\d()][^()]{3,120})\)\s*(?P<rest>.*)$"
)
CHAPTER = re.compile(rf"^(?P<name>[{_UPPER}]+(?:\s[{_UPPER}]+)?\s+(?:BÖLÜM|KISIM))\s*$")
ANNEX = re.compile(
    rf"^(?P<kind>EK|Ek|FORM)\s*{_DASH}?\s*(?P<number>\d+(?:/[A-Z])?)(?=\s*(?:[.:)]|{_DASH}|$)|\s+[{_UPPER}])"
)
PARAGRAPH = re.compile(r"^(?:\((?:Değişik|Ek|Mülga)[^)]{5,}\)\s*)?\((\d{1,2}|l)\)\s*")
CLAUSE = re.compile(r"^(?:[a-zçğıöşü]{1,2}|\d{1,2})\s?\)\s*|^[a-zçğıöşü]\.\d+\)\s*")
BULLET = re.compile(r"^[•☐✓▪●○*]\s*")
NUMBERED = re.compile(rf"^\d{{1,2}}(?:\.\d{{1,2}})*\s*(?:[.)]|{_DASH})?\s+(?=[{_UPPER}])")
HEADING = re.compile(rf"^(?:\d{{1,2}}(?:\.\d{{1,2}})*\s*(?:[.)]|{_DASH})?\s+)?[{_UPPER}][^.;:!?]{{3,110}}$")
# Belgeye eklenmiş e-imzalı dağıtım yazısı; mevzuat değildir, personel adı ve telefonu içerir.
COVER_LETTER = re.compile(r"Belge Doğrulama Kodu.{0,60}Pin Kodu", re.DOTALL)
DOT_LEADER = re.compile(r"\.{5,}|…{2,}")
# İçindekiler satırı: "Genel Hükümler....... 3". OCR'la okunmuş içindekiler sayfası anlamsız metin üretir.
TOC_LINE = re.compile(r"\.{3,}|…")
TOC_MIN_SHARE = 0.3
TOC_MIN_LINES = 4
SENTENCE_END = re.compile(rf"(?<=[.;:!?])\s+(?=[{_UPPER}(“\"a-zçğıöşü\d])")


@dataclass(frozen=True)
class Chunk:
    id: str
    document_id: int
    ordinal: int
    kind: str  # article | annex | section | table
    label: str  # "Madde 12", "Geçici Madde 1", "Ek-2"; maddesiz belgelerde boş
    heading: str
    chapter: str
    paragraphs: str  # "2-4": parçanın kapsadığı fıkralar
    page_start: int
    page_end: int
    text: str
    context: str  # belge adı > bölüm > madde

    @property
    def search_text(self) -> str:
        """Embedding ve BM25'e verilen, bağlamı eklenmiş metin."""
        return f"{self.context}\n{self.text}"


@dataclass
class Line:
    page: int
    text: str


@dataclass
class Section:
    kind: str
    label: str = ""
    heading: str = ""
    chapter: str = ""
    lines: list[Line] = field(default_factory=list)


@dataclass
class Unit:
    """Bölünmeden taşınan en küçük metin: bir paragraf, fıkra ya da bent."""

    text: str
    level: int  # 0 düz paragraf, 1 fıkra, 2 bent/madde imi
    page_start: int
    page_end: int
    paragraph: str = ""


def chunk_document(document_id: int, sha256: str, title: str, pages: list[ParsedPage]) -> list[Chunk]:
    pages = _drop_contents_pages([page for page in pages if not COVER_LETTER.search(page.text)])
    lines = _lines(pages)
    if sum(bool(ARTICLE.match(line.text)) for line in lines) >= MIN_ARTICLES:
        sections = _split_articles(lines)
    else:
        sections = _split_headings(lines)
    for section in sections:
        if _is_part_of_title(section.heading, title):
            section.heading = ""

    drafts = [draft for section in sections for draft in _section_drafts(section)]
    drafts += _table_drafts(pages, sections)
    chunks = []
    for ordinal, (section, kind, units) in enumerate(drafts):
        numbers = [unit.paragraph for unit in units if unit.paragraph]
        paragraphs = "-".join(dict.fromkeys((numbers[0], numbers[-1]))) if numbers else ""
        place = " – ".join(part for part in (section.label, section.heading) if part)
        chunks.append(
            Chunk(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{document_id}/{sha256}/{CHUNKER_VERSION}/{ordinal}")),
                document_id=document_id,
                ordinal=ordinal,
                kind=kind,
                label=section.label,
                heading=section.heading,
                chapter=section.chapter,
                paragraphs=paragraphs,
                page_start=min(unit.page_start for unit in units),
                page_end=max(unit.page_end for unit in units),
                text="\n".join(unit.text for unit in units),
                context=" > ".join(part for part in (title, section.chapter, place) if part),
            )
        )
    return chunks


def _drop_contents_pages(pages: list[ParsedPage]) -> list[ParsedPage]:
    """İçindekiler yalnızca belgenin başında, ilk maddeden önce aranır.

    Eklerdeki noktalı form alanları ("Adı Soyadı: ......") korunur.
    """
    first_article = next(
        (
            i
            for i, page in enumerate(pages)
            if any(ARTICLE.match(line.strip()) for line in page.text.split("\n"))
        ),
        0,
    )
    return [page for i, page in enumerate(pages) if i >= first_article or not _is_contents_page(page)]


def _is_contents_page(page: ParsedPage) -> bool:
    """İçindekiler sayfası: satırların önemli kısmı noktalı dolgu taşır ve sayfada hiç madde başlamaz."""
    lines = [line.strip() for line in page.text.split("\n") if line.strip()]
    if len(lines) < TOC_MIN_LINES or any(ARTICLE.match(line) for line in lines):
        return False
    return sum(bool(TOC_LINE.search(line)) for line in lines) >= len(lines) * TOC_MIN_SHARE


def _lines(pages: list[ParsedPage]) -> list[Line]:
    lines = []
    for page in pages:
        text = SPLIT_ARTICLE.sub("\nMADDE ", page.text)
        lines += [Line(page.number, line.strip()) for line in text.split("\n") if line.strip()]
    return _split_inline_paragraphs([line for line in lines if not DOT_LEADER.search(line.text)])


def _split_inline_paragraphs(lines: list[Line]) -> list[Line]:
    """Satır ortasında başlayan fıkrayı ayırır: "… ara verilmesi, (2) Kayıt dondurmak için …".

    Yalnızca beklenen sıradaki numara (bir önceki fıkra + 1), noktalama ve büyük harfle çevrili olduğunda
    bölünür; "Kanunun 7. maddesinin (2) fıkrası" ya da "bir (1) şube müdürü" gibi atıflar bölünmez.
    """
    result: list[Line] = []
    current = 0
    for line in lines:
        text = line.text
        if ARTICLE.match(text):
            current = 0
            if first := re.search(r"\((\d{1,2}|l)\)", text[:40]):
                current = 1 if first[1] in ("1", "l") else 0
        elif paragraph := PARAGRAPH.match(text):
            current = int(paragraph[1].replace("l", "1"))
        while current:
            inline = re.search(rf"(?<=[.,;:])\s+\({current + 1}\)\s+(?=[{_UPPER}])", text)
            if not inline:
                break
            result.append(Line(line.page, text[: inline.start()].strip()))
            text = text[inline.start() :].strip()
            current += 1
        result.append(Line(line.page, text))
    return result


def _is_heading(text: str) -> bool:
    words = text.lower().split()
    repeats = len(words) > 3 and len(set(words)) < len(words) * 0.7  # "Not Not Not": tablo başlığı
    return bool(HEADING.match(text)) and not repeats and not CHAPTER.match(text) and not ARTICLE.match(text)


def _is_part_of_title(heading: str, title: str) -> bool:
    words = set(re.findall(r"\w+", turkish_lower(heading)))
    return bool(words) and words <= set(re.findall(r"\w+", turkish_lower(title)))


def _split_articles(lines: list[Line]) -> list[Section]:
    preamble = Section("section")
    sections = [preamble]
    chapter = annex = ""
    last_article = 0
    expect_chapter_title = False

    for line in lines:
        current = sections[-1]
        if match := CHAPTER.match(line.text):
            chapter, expect_chapter_title = match["name"], True
            continue
        article = ARTICLE.match(line.text)
        if expect_chapter_title and not article:
            expect_chapter_title = False
            if _is_heading(line.text):
                chapter = f"{chapter} {line.text}"
                continue
        expect_chapter_title = False

        if article:
            number = int(article["number"])
            # Ek içindeki "Madde 1" ekin kendi maddesidir; ana numaralandırma sürüyorsa ek bitmiştir.
            if annex and not article["prefix"] and last_article < number <= last_article + 2:
                annex = ""
            if not annex and not article["prefix"]:
                last_article = number
            heading = ""
            if current.lines and _is_heading(current.lines[-1].text) and len(current.lines) > 1:
                heading = current.lines.pop().text
            elif current is preamble and current.lines and _is_heading(current.lines[-1].text):
                heading = current.lines.pop().text
            rest = article["rest"]
            if inline := INLINE_TITLE.match(rest):
                heading, rest = inline["title"], inline["rest"]
            prefix = {"g": "Geçici ", "e": "Ek "}.get((article["prefix"] or " ")[0].lower(), "")
            label = f"{prefix}Madde {number}{article['suffix'] or ''}"
            section = Section("article", f"{annex}, {label}" if annex else label, heading, chapter)
            section.lines = [Line(line.page, rest)] if rest else []
            sections.append(section)
        elif last_article and (match := ANNEX.match(line.text)):
            annex = f"{'Form' if match['kind'] == 'FORM' else 'Ek'}-{match['number']}"
            heading = line.text[match.end() :].strip(" .:)-–—")
            sections.append(Section("annex", annex, heading if len(heading) <= 150 else "", "", [line]))
        else:
            current.lines.append(line)

    if sum(len(line.text) for line in preamble.lines) < MIN_PREAMBLE_CHARS:
        sections.remove(preamble)
    return _drop_annex_index([section for section in sections if _has_letters(section.lines)])


def _has_letters(lines: list[Line]) -> bool:
    return any(char.isalpha() for line in lines for char in line.text)


def _drop_annex_index(sections: list[Section]) -> list[Section]:
    """Ek listesindeki tek satırlık girdileri, aynı ekin asıl metni varsa atar."""
    full = {section.label for section in sections if section.kind == "annex" and len(section.lines) > 1}
    return [s for s in sections if s.kind != "annex" or len(s.lines) > 1 or s.label not in full]


def _split_headings(lines: list[Line]) -> list[Section]:
    """Maddesiz belgeleri (kılavuz, form, esaslar) başlıklarından böler."""
    sections = [Section("section")]
    for index, line in enumerate(lines):
        following = lines[index + 1].text if index + 1 < len(lines) else ""
        previous = lines[index - 1].text if index else ""
        starts_block = not previous or previous[-1] in ".:;!?”" or _is_heading(previous)
        continues = following[:1].islower()
        if _is_heading(line.text) and starts_block and not continues:
            sections.append(Section("section", heading=line.text))
        sections[-1].lines.append(line)
    return _merge_small([section for section in sections if section.lines])


def _merge_small(sections: list[Section]) -> list[Section]:
    merged: list[Section] = []
    size = 0
    for section in sections:
        length = sum(len(line.text) for line in section.lines)
        # Yalnızca başlıktan oluşan bölüm, altındaki metinden ayrı kalmamalı.
        if merged and (size + length <= TARGET_CHARS // 2 or size < MIN_TAIL_CHARS):
            if size < MIN_TAIL_CHARS and section.heading:
                merged[-1].heading = section.heading
            merged[-1].lines += section.lines
            size += length
        else:
            merged.append(section)
            size = length
    return merged


def _units(lines: list[Line], keep_lines: bool) -> list[Unit]:
    """`keep_lines`: puan tablosu gibi eklerde satır sonları anlam taşır, korunur."""
    units: list[Unit] = []
    for line in lines:
        paragraph = PARAGRAPH.match(line.text)
        if paragraph:
            number = paragraph[1].replace("l", "1")  # OCR ve bazı PDF'ler "(1)" yerine "(l)" yazıyor
            units.append(Unit(line.text, 1, line.page, line.page, number))
        elif CLAUSE.match(line.text) or BULLET.match(line.text):
            units.append(Unit(line.text, 2, line.page, line.page))
        elif not units or (units[-1].text[-1:] in ".:;!?" and not line.text[0].islower()):
            units.append(Unit(line.text, 0, line.page, line.page))
        else:
            last = units[-1]
            if len(last.text) > TARGET_CHARS:
                last = _start_continuation(units, line.page)
            last.text += f"{chr(10) if keep_lines else ' '}{line.text}" if last.text else line.text
            last.page_end = line.page
    return [part for unit in units for part in _split_long(unit)]


def _start_continuation(units: list[Unit], page: int) -> Unit:
    """Uzayan metni son cümle sonundan keser; böylece sayfa numarası parçanın kendi sayfasını gösterir."""
    last = units[-1]
    ends = [match for match in SENTENCE_END.finditer(last.text) if match.start() > TARGET_CHARS // 2]
    tail = ""
    if ends:
        tail = last.text[ends[-1].end() :]
        last.text = last.text[: ends[-1].start()]
    units.append(Unit(tail, last.level, last.page_end if tail else page, page, last.paragraph))
    return units[-1]


def _split_long(unit: Unit) -> list[Unit]:
    if len(unit.text) <= MAX_CHARS:
        return [unit]
    pieces: list[str] = []
    for sentence in SENTENCE_END.split(unit.text):
        while len(sentence) > MAX_CHARS:
            cut = sentence.rfind(" ", 0, TARGET_CHARS)
            cut = cut if cut > 0 else TARGET_CHARS
            pieces.append(sentence[:cut])
            sentence = sentence[cut:].strip()
        if pieces and len(pieces[-1]) + len(sentence) < TARGET_CHARS:
            pieces[-1] += f" {sentence}"
        else:
            pieces.append(sentence)
    return [Unit(piece, unit.level, unit.page_start, unit.page_end, unit.paragraph) for piece in pieces]


def _size(units: list[Unit]) -> int:
    return sum(len(unit.text) + 1 for unit in units)


def _section_drafts(section: Section) -> list[tuple[Section, str, list[Unit]]]:
    units = _units(section.lines, keep_lines=section.kind == "annex")
    if _size(units) <= MAX_CHARS:
        return [(section, section.kind, units)]

    groups: list[list[Unit]] = [[]]
    lead: Unit | None = None  # bölünen fıkranın "(1) Bu Yönergede geçen;" gibi giriş cümlesi
    for unit in units:
        if groups[-1] and _size(groups[-1]) + len(unit.text) > TARGET_CHARS:
            repeat_lead = unit.level == 2 and lead and len(lead.text) <= MAX_LEAD_CHARS
            groups.append([lead] if repeat_lead and lead else [])
        groups[-1].append(unit)
        if unit.level < 2:
            lead = unit if unit.text.endswith((":", ";", ",")) or unit.level == 1 else None
    if len(groups) > 1:
        tail = [unit for unit in groups[-1] if unit is not lead or len(groups[-1]) == 1]
        if _size(tail) < MIN_TAIL_CHARS and _size(groups[-2]) + _size(tail) <= MAX_CHARS:
            groups[-2] += [unit for unit in tail if unit not in groups[-2]]
            groups.pop()
    return [(section, section.kind, group) for group in groups]


def _table_owner(table: str, page: int, sections: list[Section]) -> Section:
    """Tablonun geçtiği bölümü, aynı sayfadaki bölümlerle sözcük ortaklığından bulur."""
    words = set(re.findall(r"\w+", table))
    best, best_score = Section("section"), 0
    for section in sections:
        text = " ".join(line.text for line in section.lines if line.page == page)
        score = len(words & set(re.findall(r"\w+", text)))
        if score > best_score:
            best, best_score = section, score
    return best


def _table_drafts(pages: list[ParsedPage], sections: list[Section]) -> list[tuple[Section, str, list[Unit]]]:
    drafts = []
    for page in pages:
        for table in page.tables:
            owner = _table_owner(table, page.number, sections)
            rows = table.split("\n")
            cells = [cell.strip() for row in rows for cell in row.split(" | ")]
            is_approval_box = "Senato Kararının Tarih" in rows[0]
            is_form = sum(map(bool, cells)) < len(cells) * 0.6
            if len(rows) < 3 or len(table) < MIN_TABLE_CHARS or is_approval_box or is_form:
                continue
            header, group = rows[0], [rows[0]]
            for row in rows[1:]:
                if len(group) > 1 and len("\n".join(group)) + len(row) > MAX_CHARS:
                    drafts.append((owner, "table", [Unit("\n".join(group), 0, page.number, page.number)]))
                    group = [header]
                group.append(row)
            drafts.append((owner, "table", [Unit("\n".join(group), 0, page.number, page.number)]))
    return drafts
