from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class SourceDocument:
    """Sitede listelenen bir belge kaydı."""

    id: int
    title: str
    file_path: str
    publication_date: date | None
    categories: tuple[str, ...]
    status: str
    updated_at: str | None = None


@dataclass(frozen=True)
class StoredFile:
    """İndirilmiş PDF'in içerik özetiyle adlandırılmış kopyası."""

    sha256: str
    filename: str
    size: int
    etag: str | None
    changed: bool


@dataclass
class ParsedPage:
    number: int
    text: str
    method: str  # text | ocr | blank
    flags: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)


@dataclass
class DocumentHeader:
    """İlk sayfadaki "Senato Karar No / Revizyon Tarihi" kutusu."""

    senate_decision_no: str | None = None
    first_published: date | None = None
    revision_date: date | None = None
    revision_no: str | None = None


@dataclass
class ParsedDocument:
    pages: list[ParsedPage]
    header: DocumentHeader

    @property
    def text(self) -> str:
        return "\n".join(page.text for page in self.pages)
