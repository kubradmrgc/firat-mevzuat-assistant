import csv
import json
from pathlib import Path

from .versioning import ReviewItem, VersionCandidate, VersionResult

REASONS = {
    "tarih_belirsiz": "Aynı ad, tarih belirsiz",
    "benzer_belge": "Benzer belgeler",
    "kaldirma_hukmu": "Metinde kaldırma hükmü var",
    "durum_celiskisi": "Durum ve kategori çelişiyor",
    "ana_metin_eksik": "Ana metin yürürlükte değil",
}


def _describe(doc: VersionCandidate) -> str:
    when = doc.effective_date.strftime("%d.%m.%Y") if doc.effective_date else "tarihsiz"
    return f"{doc.id}: {doc.title} ({when})"


def write_review_list(
    directory: Path, documents: dict[int, VersionCandidate], review: list[ReviewItem]
) -> Path:
    """Yetkili birimin dolduracağı onay listesi (Excel'de açılabilen CSV)."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "onay-listesi.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(["Neden", "Belgeler", "Açıklama", "Geçerli belge no (doldurunuz)", "Not"])
        for item in sorted(review, key=lambda i: (i.reason, i.document_ids)):
            described = "\n".join(_describe(documents[i]) for i in item.document_ids)
            writer.writerow([REASONS[item.reason], described, item.detail, "", ""])
    return path


def write_superseded_list(
    directory: Path, documents: dict[int, VersionCandidate], result: VersionResult
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "eski-surumler.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(["Aramadan çıkarılan", "Geçerli sayılan", "Gerekçe"])
        for old, new in sorted(result.superseded_by.items()):
            writer.writerow([_describe(documents[old]), _describe(documents[new]), result.reasons[old]])
    return path


UNCONFIRMED_FILE = "teyit-bekleyen.json"


def write_unconfirmed(directory: Path, review: list[ReviewItem]) -> Path:
    """Onay listesindeki belgeler.

    Yürürlükleri yetkili birimce teyit edilene kadar arayüzde uyarıyla gösterilir.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / UNCONFIRMED_FILE
    ids = sorted({doc_id for item in review for doc_id in item.document_ids})
    path.write_text(json.dumps({"document_ids": ids}, indent=2), encoding="utf-8")
    return path


def read_unconfirmed(directory: Path) -> set[int]:
    path = directory / UNCONFIRMED_FILE
    if not path.exists():
        return set()
    return set(json.loads(path.read_text(encoding="utf-8"))["document_ids"])
