import httpx
import pytest

from ingestion.discover import Discoverer, DiscoveryError
from ingestion.http import PoliteClient
from ingestion.pipeline import refresh_versions, run
from ingestion.store import Registry

from .conftest import article_text, make_pdf


@pytest.fixture
def registry(settings):
    store = Registry(settings.db_path)
    yield store
    store.close()


def add_documents(site, count):
    for i in range(1, count + 1):
        title = f"KONU{i}{'ABCDEFGHIJ'[i] * 9} YÖNERGESİ"
        site.add(i, title, make_pdf(article_text(title, f"kelime{i}x")))


def test_discovery_recovers_documents_skipped_by_api_pagination(site, client):
    add_documents(site, 5)
    site.add(6, "KATEGORİSİZ KILAVUZ", b"%PDF-", categories=())
    site.hidden_from_listing = {2, 6}
    assert [d.id for d in Discoverer(client).discover()] == [1, 2, 3, 4, 5, 6]


def test_discovery_stops_when_home_and_api_counts_differ(site, client):
    add_documents(site, 3)
    site.total_override = 4
    with pytest.raises(DiscoveryError):
        Discoverer(client).discover()


def test_second_run_downloads_and_parses_nothing(site, client, settings, registry):
    add_documents(site, 3)
    first = run(settings, client, registry)
    second = run(settings, client, registry)
    assert (first.changed_files, first.parsed_now, first.searchable) == (3, 3, 3)
    assert (second.changed_files, second.parsed_now, second.searchable) == (0, 0, 3)
    assert site.pdf_downloads == 3


def test_changed_file_is_reparsed(site, client, settings, registry):
    add_documents(site, 2)
    run(settings, client, registry)
    old_sha = registry.documents()[0]["sha256"]
    site.files["/uploadedfiles/1.pdf"] = make_pdf("YENİ METİN " * 30)
    summary = run(settings, client, registry)
    assert summary.changed_files == summary.parsed_now == 1
    assert registry.documents()[0]["sha256"] != old_sha


def test_document_removed_from_site_is_unlisted(site, client, settings, registry):
    settings.max_document_drop_ratio = 0.5
    add_documents(site, 3)
    run(settings, client, registry)
    del site.documents[2]
    assert run(settings, client, registry).searchable == 2
    assert {row["id"]: row["listed"] for row in registry.documents()} == {1: 1, 2: 0, 3: 1}


def test_sudden_drop_keeps_published_list(site, client, settings, registry):
    add_documents(site, 5)
    run(settings, client, registry)
    for doc_id in (1, 2, 3):
        del site.documents[doc_id]
    with pytest.raises(DiscoveryError):
        run(settings, client, registry)
    assert registry.listed_count() == 5


def test_broken_document_is_reported_and_others_continue(site, client, settings, registry):
    add_documents(site, 2)
    site.add(3, "BOZUK YÖNERGE", b"<html>hata</html>")
    summary = run(settings, client, registry)
    assert list(summary.errors) == [3]
    assert summary.searchable == 2


def test_older_same_title_is_not_searchable(site, client, settings, registry):
    title = "FIRAT ÜNİVERSİTESİ YURT YÖNERGESİ"
    site.add(1, title, make_pdf(article_text(title, "a")), published="2024-07-10")
    site.add(2, title, make_pdf(article_text(title, "b")), published="2026-01-15")
    summary = run(settings, client, registry)
    assert (summary.superseded, summary.searchable) == (1, 1)
    assert registry.documents()[0]["superseded_by"] == 2


def test_decision_is_applied_without_visiting_the_site(site, client, settings, registry):
    add_documents(site, 2)
    run(settings, client, registry)
    settings.decisions_path.write_text(
        '{"decisions": [{"document_ids": [1, 2], "keep": [2], "note": "onay"}]}', encoding="utf-8"
    )
    downloads = site.pdf_downloads
    refresh_versions(settings, registry)
    assert [row["superseded_by"] for row in registry.documents()] == [2, None]
    assert site.pdf_downloads == downloads


def test_client_retries_temporary_errors(settings):
    responses = iter([httpx.Response(503), httpx.ConnectTimeout("x"), httpx.Response(200, text="tamam")])

    def handler(_request):
        result = next(responses)
        if isinstance(result, Exception):
            raise result
        return result

    with PoliteClient(settings, transport=httpx.MockTransport(handler)) as client:
        assert client.get("/").text == "tamam"
