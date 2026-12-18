import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from urllib.parse import urljoin

from .config import Settings
from .discover import Discoverer, DiscoveryError
from .download import download_pdf
from .http import PoliteClient
from .models import ParsedDocument, SourceDocument
from .parse import PARSER_VERSION, PdfParser
from .report import write_review_list, write_superseded_list, write_unconfirmed
from .store import Registry
from .versioning import VersionCandidate, VersionResult, document_type, load_decisions, resolve_versions

log = logging.getLogger(__name__)


@dataclass
class RunSummary:
    listed: int = 0
    changed_files: int = 0
    parsed_now: int = 0
    pages: int = 0
    ocr_pages: int = 0
    superseded: int = 0
    searchable: int = 0
    review_items: int = 0
    errors: dict[int, str] = field(default_factory=dict)
    empty_documents: list[int] = field(default_factory=list)


def run(settings: Settings, client: PoliteClient, registry: Registry) -> RunSummary:
    run_id = registry.start_run(_now())
    summary = RunSummary()
    try:
        _run(settings, client, registry, summary)
    except Exception as error:
        registry.finish_run(run_id, _now(), "failed", {"error": str(error)})
        raise
    registry.finish_run(run_id, _now(), "partial" if summary.errors else "ok", vars(summary))
    return summary


def _run(settings: Settings, client: PoliteClient, registry: Registry, summary: RunSummary) -> None:
    sources = Discoverer(client).discover()
    _check_drop(len(sources), registry.listed_count(), settings.max_document_drop_ratio)
    summary.listed = len(sources)

    parser = PdfParser(settings.tessdata_path, settings.ocr_dpi)
    processed: dict[int, tuple[SourceDocument, str, ParsedDocument]] = {}
    for index, source in enumerate(sources, 1):
        try:
            processed[source.id] = _process(settings, client, registry, parser, source, summary)
        except Exception as error:
            # Tek bir bozuk belge diğerlerini durdurmaz; rapora yazılır, varsa eski kaydı korunur.
            log.exception("Belge %d işlenemedi", source.id)
            summary.errors[source.id] = f"{type(error).__name__}: {error}"
        if index % 10 == 0 or index == len(sources):
            log.info("%d/%d belge işlendi", index, len(sources))

    candidates = {
        doc_id: VersionCandidate(
            id=doc_id,
            title=source.title,
            text=parsed.text,
            publication_date=source.publication_date,
            revision_date=parsed.header.revision_date,
            categories=source.categories,
            status=source.status,
        )
        for doc_id, (source, _, parsed) in processed.items()
    }
    versions = resolve_versions(list(candidates.values()), load_decisions(settings.decisions_path))

    seen_at = _now()
    rows = []
    for doc_id, (source, sha256, parsed) in processed.items():
        ocr_pages = sum(page.method == "ocr" for page in parsed.pages)
        summary.pages += len(parsed.pages)
        summary.ocr_pages += ocr_pages
        if not parsed.text.strip():
            summary.empty_documents.append(doc_id)
        rows.append(
            {
                "id": doc_id,
                "title": source.title,
                "type": document_type(source.title),
                "categories": json.dumps(source.categories, ensure_ascii=False),
                "publication_date": source.publication_date and source.publication_date.isoformat(),
                "revision_date": parsed.header.revision_date and parsed.header.revision_date.isoformat(),
                "senate_decision_no": parsed.header.senate_decision_no,
                "revision_no": parsed.header.revision_no,
                "pdf_url": urljoin(settings.source_base_url, source.file_path),
                "page_count": len(parsed.pages),
                "ocr_pages": ocr_pages,
                "sha256": sha256,
                "parser_version": PARSER_VERSION,
                "listed": int(source.status == "published"),
                "superseded_by": versions.superseded_by.get(doc_id),
                "superseded_reason": versions.reasons.get(doc_id),
                "last_seen_at": seen_at,
            }
        )
    registry.publish(rows, {source.id for source in sources})
    write_review_list(settings.reports_path, candidates, versions.review)
    write_unconfirmed(settings.reports_path, versions.review)
    write_superseded_list(settings.reports_path, candidates, versions)
    summary.superseded = len(versions.superseded_by)
    summary.searchable = sum(row["listed"] and row["superseded_by"] is None for row in rows)
    summary.review_items = len(versions.review)


def refresh_versions(settings: Settings, registry: Registry) -> VersionResult:
    """Siteye bağlanmadan, eldeki belgelerle sürüm kararlarını yeniden uygular."""
    candidates = {}
    for row in registry.documents():
        if not row["listed"]:
            continue
        candidates[row["id"]] = VersionCandidate(
            id=row["id"],
            title=row["title"],
            text=registry.get_parsed(row["sha256"], row["parser_version"]).text,
            publication_date=_parse_iso(row["publication_date"]),
            revision_date=_parse_iso(row["revision_date"]),
            categories=tuple(json.loads(row["categories"])),
        )
    versions = resolve_versions(list(candidates.values()), load_decisions(settings.decisions_path))
    registry.update_versions(versions.superseded_by, versions.reasons)
    write_review_list(settings.reports_path, candidates, versions.review)
    write_unconfirmed(settings.reports_path, versions.review)
    write_superseded_list(settings.reports_path, candidates, versions)
    return versions


def _parse_iso(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _process(
    settings, client, registry, parser, source, summary
) -> tuple[SourceDocument, str, ParsedDocument]:
    file = download_pdf(client, source.file_path, source.id, settings.raw_path, registry.get_file(source.id))
    registry.save_file(source.id, file)
    summary.changed_files += file.changed
    parsed = registry.get_parsed(file.sha256, PARSER_VERSION)
    if parsed is None:
        parsed = parser.parse(settings.raw_path / file.filename)
        registry.save_parsed(file.sha256, PARSER_VERSION, parsed)
        summary.parsed_now += 1
    return source, file.sha256, parsed


def _check_drop(current: int, previous: int, max_ratio: float) -> None:
    if previous and current < previous * (1 - max_ratio):
        raise DiscoveryError(f"Belge sayısı {previous} → {current} düştü; güncelleme durduruldu.")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
