"""Belge kayıt defteri (SQLite).

İndirilen dosyalar ve ayrıştırma sonuçları hemen saklanır, böylece yarıda kesilen bir
çalıştırma kaldığı yerden sürer. `documents` tablosu ise tek işlemde güncellenir; hatalı
bir çalıştırma yayındaki listeyi bozmaz.
"""

import json
import sqlite3
from dataclasses import asdict
from datetime import date
from pathlib import Path

from .models import DocumentHeader, ParsedDocument, ParsedPage, StoredFile

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    document_id INTEGER PRIMARY KEY,
    sha256 TEXT NOT NULL, filename TEXT NOT NULL, size INTEGER NOT NULL, etag TEXT
);
CREATE TABLE IF NOT EXISTS parsed (
    sha256 TEXT NOT NULL, parser_version INTEGER NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY (sha256, parser_version)
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL, type TEXT NOT NULL, categories TEXT NOT NULL,
    publication_date TEXT, revision_date TEXT, senate_decision_no TEXT, revision_no TEXT,
    pdf_url TEXT NOT NULL, page_count INTEGER NOT NULL, ocr_pages INTEGER NOT NULL,
    sha256 TEXT NOT NULL, parser_version INTEGER NOT NULL,
    listed INTEGER NOT NULL, superseded_by INTEGER, superseded_reason TEXT,
    last_seen_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL, summary TEXT
);
CREATE VIEW IF NOT EXISTS searchable_documents AS
    SELECT * FROM documents WHERE listed = 1 AND superseded_by IS NULL;
"""


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _from_iso(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


class Registry:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    def start_run(self, started_at: str) -> int:
        with self._db:
            return self._db.execute(
                "INSERT INTO runs (started_at, status) VALUES (?, 'running')", (started_at,)
            ).lastrowid

    def finish_run(self, run_id: int, finished_at: str, status: str, summary: dict) -> None:
        with self._db:
            self._db.execute(
                "UPDATE runs SET finished_at = ?, status = ?, summary = ? WHERE id = ?",
                (finished_at, status, json.dumps(summary, ensure_ascii=False), run_id),
            )

    def get_file(self, document_id: int) -> StoredFile | None:
        row = self._db.execute("SELECT * FROM files WHERE document_id = ?", (document_id,)).fetchone()
        return StoredFile(row["sha256"], row["filename"], row["size"], row["etag"], False) if row else None

    def save_file(self, document_id: int, file: StoredFile) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?)",
                (document_id, file.sha256, file.filename, file.size, file.etag),
            )

    def get_parsed(self, sha256: str, parser_version: int) -> ParsedDocument | None:
        row = self._db.execute(
            "SELECT payload FROM parsed WHERE sha256 = ? AND parser_version = ?", (sha256, parser_version)
        ).fetchone()
        if row is None:
            return None
        payload = json.loads(row["payload"])
        header = payload["header"]
        header["first_published"] = _from_iso(header["first_published"])
        header["revision_date"] = _from_iso(header["revision_date"])
        return ParsedDocument([ParsedPage(**page) for page in payload["pages"]], DocumentHeader(**header))

    def save_parsed(self, sha256: str, parser_version: int, parsed: ParsedDocument) -> None:
        payload = json.dumps(asdict(parsed), ensure_ascii=False, default=date.isoformat)
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO parsed VALUES (?, ?, ?)", (sha256, parser_version, payload)
            )

    def listed_count(self) -> int:
        return self._db.execute("SELECT COUNT(*) FROM documents WHERE listed = 1").fetchone()[0]

    def documents(self) -> list[sqlite3.Row]:
        return self._db.execute("SELECT * FROM documents ORDER BY id").fetchall()

    def searchable(self) -> list[sqlite3.Row]:
        return self._db.execute("SELECT * FROM searchable_documents ORDER BY id").fetchall()

    def update_versions(self, superseded_by: dict[int, int], reasons: dict[int, str]) -> None:
        with self._db:
            self._db.execute("UPDATE documents SET superseded_by = NULL, superseded_reason = NULL")
            self._db.executemany(
                "UPDATE documents SET superseded_by = ?, superseded_reason = ? WHERE id = ?",
                [(new, reasons[old], old) for old, new in superseded_by.items()],
            )

    def publish(self, rows: list[dict], listed_ids: set[int]) -> None:
        """Yeni belge listesini tek işlemde yayına alır; siteden kalkanları listeden çıkarır."""
        with self._db:
            self._db.executemany(
                """INSERT OR REPLACE INTO documents VALUES (
                    :id, :title, :type, :categories, :publication_date, :revision_date,
                    :senate_decision_no, :revision_no, :pdf_url, :page_count, :ocr_pages,
                    :sha256, :parser_version, :listed, :superseded_by, :superseded_reason, :last_seen_at
                )""",
                rows,
            )
            known = {row["id"] for row in self._db.execute("SELECT id FROM documents")}
            self._db.executemany(
                "UPDATE documents SET listed = 0 WHERE id = ?", [(i,) for i in known - listed_ids]
            )
