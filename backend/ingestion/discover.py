"""Sitedeki yürürlükteki belgelerin eksiksiz listesini çıkarır.

Sitenin JSON API'si aynı tarihli kayıtları sayfalar arasında tekrarladığı için bazı belgeleri
hiç döndürmez. Bu yüzden belge listesi ana sayfa HTML'inden, üst veriler API'den alınır ve
ikisi birbirine karşı doğrulanır.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime

from selectolax.lexbor import LexborHTMLParser

from .http import PoliteClient
from .models import SourceDocument

log = logging.getLogger(__name__)

PDF_CLICK = re.compile(r"handlePdfClick\((\d+),\s*'([^']+)'\)")


class DiscoveryError(RuntimeError):
    """Belge listesi güvenilir biçimde çıkarılamadı."""


@dataclass(frozen=True)
class HomeRow:
    id: int
    title: str
    file_path: str
    publication_date: date | None


def _clean(text: str) -> str:
    return " ".join(text.split())


def parse_home(html: str) -> dict[int, HomeRow]:
    rows: dict[int, HomeRow] = {}
    for tr in LexborHTMLParser(html).css("#mevzuatBody tr"):
        cells = tr.css("td")
        link = tr.css_first("a[onclick]")
        match = PDF_CLICK.search(link.attributes.get("onclick") or "") if link else None
        if not match or len(cells) < 2:
            continue
        try:
            published = datetime.strptime(_clean(cells[0].text()), "%d.%m.%Y").date()
        except ValueError:
            published = None
        doc_id = int(match.group(1))
        rows[doc_id] = HomeRow(doc_id, _clean(cells[1].text()), match.group(2), published)
    return rows


class Discoverer:
    def __init__(self, client: PoliteClient):
        self._client = client

    def discover(self) -> list[SourceDocument]:
        home = parse_home(self._client.get("/").text)
        records, total = self._list(category_id="all")
        if not home or len(home) != total:
            raise DiscoveryError(f"Ana sayfada {len(home)}, API'de {total} belge var; liste doğrulanamadı.")

        missing = home.keys() - records.keys()
        if missing:
            log.info("API sayfalaması %d belgeyi atladı, kategorilerden tamamlanıyor", len(missing))
            for category_id in self._category_ids(records):
                if not missing:
                    break
                records |= self._list(category_id=category_id)[0]
                missing = home.keys() - records.keys()
        for doc_id in sorted(missing):
            records |= self._list(category_id="all", search=home[doc_id].title)[0]
        missing = home.keys() - records.keys()
        if missing:
            raise DiscoveryError(f"Üst verisi alınamayan belgeler: {sorted(missing)}")

        return [self._merge(home[doc_id], records[doc_id]) for doc_id in sorted(home)]

    def _list(self, category_id: str | int, search: str = "") -> tuple[dict[int, dict], int]:
        records: dict[int, dict] = {}
        page = last_page = 1
        total = 0
        while page <= last_page:
            params = {"category_id": category_id, "search": search, "search_scope": "title", "page": page}
            payload = self._client.get("/get-regulations", params=params).json()
            records |= {item["id"]: item for item in payload["data"]}
            last_page, total = payload["last_page"], payload["total"]
            page += 1
        return records, total

    @staticmethod
    def _category_ids(records: dict[int, dict]) -> list[int]:
        return sorted({c["id"] for r in records.values() for c in r.get("categories") or []}, reverse=True)

    @staticmethod
    def _merge(row: HomeRow, record: dict) -> SourceDocument:
        return SourceDocument(
            id=row.id,
            title=row.title,
            file_path=row.file_path,
            publication_date=row.publication_date,
            categories=tuple(_clean(c["name"]) for c in record.get("categories") or []),
            status=record["status"],
            updated_at=record.get("updated_at"),
        )
