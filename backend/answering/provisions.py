"""Bulunan maddeleri, modelin numarasıyla gösterebileceği tek tek hükümlere ayırır."""

import re
from dataclasses import dataclass, replace

from retrieval.search import Hit

MAX_LENGTH = 700
_SENTENCE_END = re.compile(r"(?<=[a-zçğıöşü)]\.)\s+(?=[A-ZÇĞİÖŞÜ])")
_ITEM = re.compile(r"^(?:[a-zçğıöşü]{1,2}\)|\([a-zçğıöşü]\)|\d{1,2}[.)]\s|[-•])")
_PARAGRAPH = re.compile(r"^\(\d{1,2}\)")
# "aşağıdaki tabloda verilen oranlarda": tablonun satırları ayrı hüküm olursa model yalnızca giriş
# cümlesini seçip oranları göremiyor (ör. geçiş hükmündeki yıllara göre puan oranları).
_TABLE_LEAD = re.compile(r"aşağıdaki (?:tablo|çizelge|cetvel)", re.IGNORECASE)


@dataclass(frozen=True)
class Provision:
    number: int
    hit: Hit
    text: str
    intro: str = ""  # bendin bağlı olduğu "aşağıdaki şartlar aranır:" cümlesi

    @property
    def full_text(self) -> str:
        return f"{self.intro}\n{self.text}" if self.intro else self.text


def split_into_provisions(articles: list[list[Hit]]) -> list[list[Provision]]:
    number, result = 0, []
    for parts in articles:
        provisions: list[Provision] = []
        for hit in parts:
            intro = ""
            table: Provision | None = None
            for line in filter(None, (line.strip() for line in hit.payload["text"].split("\n"))):
                is_item = bool(_ITEM.match(line))
                if table and not is_item and not _PARAGRAPH.match(line):
                    table = replace(table, text=f"{table.text}\n{line}")
                    provisions[-1] = table
                    continue
                table = None
                if not is_item:
                    intro = ""
                for text in _shorten(line):
                    number += 1
                    provisions.append(Provision(number, hit, text, intro if is_item else ""))
                if not is_item and line.endswith((":", ";")):
                    intro = line
                if _TABLE_LEAD.search(line) and len(provisions[-1].text) <= MAX_LENGTH:
                    table = provisions[-1]
        result.append(provisions)
    return result


def _shorten(line: str) -> list[str]:
    """Çok uzun fıkrayı cümle sınırlarından böler; kısa fıkra bütün kalır ki koşulları kopmasın."""
    if len(line) <= MAX_LENGTH:
        return [line]
    pieces = [""]
    for sentence in _SENTENCE_END.split(line):
        if pieces[-1] and len(pieces[-1]) + len(sentence) > MAX_LENGTH:
            pieces.append("")
        pieces[-1] = f"{pieces[-1]} {sentence}".strip()
    return pieces
