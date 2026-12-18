import re

import httpx
import pymupdf
import pytest

from ingestion.config import PROJECT_ROOT, Settings
from ingestion.http import PoliteClient


def make_pdf(*pages: str) -> bytes:
    pdf = pymupdf.open()
    for text in pages:
        html = "".join(f"<p>{line}</p>" for line in text.split("\n"))
        pdf.new_page().insert_htmlbox(pymupdf.Rect(50, 50, 550, 800), html)
    return pdf.tobytes()


def article_text(title: str, marker: str) -> str:
    """Belgeye özgü kelimeler içeren, yeterince uzun örnek mevzuat metni."""
    body = " ".join(f"{marker}{i}" for i in range(120))
    return f"{title}\nMADDE 1- (1) Bu Yönergenin amacı {body} düzenlemektir."


class FakeSite:
    """Gerçek sitenin davranışını, sayfalama hatası dâhil, taklit eder."""

    PER_PAGE = 2

    def __init__(self):
        self.documents: dict[int, dict] = {}
        self.files: dict[str, bytes] = {}
        self.hidden_from_listing: set[int] = set()
        self.total_override: int | None = None
        self.pdf_downloads = 0

    def add(self, doc_id, title, content, published="2025-01-01", categories=((7, "Öğrenci İşleri"),)):
        path = f"/uploadedfiles/{doc_id}.pdf"
        self.files[path] = content
        self.documents[doc_id] = {
            "id": doc_id,
            "title": title,
            "publication_date": f"{published}T00:00:00.000000Z",
            "file_path": path,
            "status": "published",
            "updated_at": "2025-01-01T00:00:00.000000Z",
            "categories": [{"id": i, "name": n} for i, n in categories],
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/":
            return httpx.Response(200, text=self._home())
        if path == "/get-regulations":
            return httpx.Response(200, json=self._listing(request.url.params))
        if path in self.files:
            content = self.files[path]
            etag = f'"{hash(content)}"'
            if request.headers.get("if-none-match") == etag:
                return httpx.Response(304)
            self.pdf_downloads += 1
            return httpx.Response(200, content=content, headers={"etag": etag})
        return httpx.Response(404)

    def _home(self) -> str:
        rows = "".join(
            f"<tr><td>{'.'.join(reversed(d['publication_date'][:10].split('-')))}</td><td> {d['title']} </td>"
            f"<td>x</td><td><a onclick=\"handlePdfClick({d['id']}, '{d['file_path']}')\">pdf</a></td></tr>"
            for d in self.documents.values()
        )
        script = "<script>`<tr><td>${x}</td></tr>`</script>"
        return f"<table><tbody id='mevzuatBody'>{rows}</tbody></table>{script}"

    def _listing(self, params) -> dict:
        items = list(self.documents.values())
        if params["category_id"] != "all":
            items = [d for d in items if int(params["category_id"]) in {c["id"] for c in d["categories"]}]
        elif params["search"]:
            items = [d for d in items if params["search"] in d["title"]]
        total = len(items)
        if params["category_id"] == "all" and not params["search"]:
            visible = [d for d in items if d["id"] not in self.hidden_from_listing]
            items = visible + visible[: total - len(visible)]  # eksik kayıtların yerine tekrarlar gelir
            total = self.total_override or total
        page = int(params["page"])
        return {
            "data": items[(page - 1) * self.PER_PAGE : page * self.PER_PAGE],
            "last_page": max(1, -(-len(items) // self.PER_PAGE)),
            "total": total,
        }


@pytest.fixture
def site():
    return FakeSite()


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        request_delay_seconds=0,
        retry_backoff_seconds=0,
        tessdata_dir=PROJECT_ROOT / "tessdata",
        version_decisions_path=tmp_path / "decisions.json",
    )


@pytest.fixture
def client(site, settings):
    with PoliteClient(settings, transport=httpx.MockTransport(site.handle)) as http:
        yield http


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)
