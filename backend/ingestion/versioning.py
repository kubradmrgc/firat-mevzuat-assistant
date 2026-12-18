"""Aynı mevzuatın birden çok sürümünü bulur.

Adı aynı olan belgelerde en yenisi geçerli sayılır. Kesin olmayan her durum otomatik
karara bağlanmaz, onay listesine yazılır.
"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from itertools import combinations
from pathlib import Path

from rapidfuzz import fuzz

from .textnorm import turkish_lower, words

CONTENT_OVERLAP = 0.35
TITLE_SIMILARITY = 88
REPEAL_TITLE_SIMILARITY = 93
MIN_REPEALED_TITLE = 12
SHINGLE = 5
MIN_SHINGLES = 50

DOCUMENT_TYPES = [
    ("kanun", "Kanun"), ("yönetmeli", "Yönetmelik"), ("yönerge", "Yönerge"),
    ("usul", "Usul ve Esaslar"), ("esas", "Usul ve Esaslar"), ("ilkeler", "Usul ve Esaslar"),
    ("kılavuz", "Kılavuz"), ("form", "Form"), ("tablo", "Tablo"), ("program", "Program"),
]  # fmt: skip

REPEAL_VERB = re.compile(r"yürürlükten\s+(?:kaldırılmıştır|kalkar|kaldırılır)", re.IGNORECASE)
REPEAL_WINDOW = 600
SENTENCE_START = re.compile(r"[.;:]\s+(?=[A-ZÇĞİÖŞÜ(])|\b(?:MADDE|Madde)\s*\d+\s*\W")
# Başlıkların ayırt edici olmayan kelimeleri
GENERIC_TITLE_WORDS = {
    "fırat", "üniversitesi", "üniversitesinde", "yönergesi", "yönerge", "yönetmeliği", "yönetmelik",
    "esasları", "esaslar", "usul", "ve", "ile", "için", "dair", "ilişkin",
}  # fmt: skip


@dataclass(frozen=True)
class VersionCandidate:
    id: int
    title: str
    text: str
    publication_date: date | None
    revision_date: date | None
    categories: tuple[str, ...] = ()
    status: str = "published"

    @property
    def effective_date(self) -> date | None:
        return max(filter(None, (self.publication_date, self.revision_date)), default=None)


@dataclass(frozen=True)
class ReviewItem:
    reason: str
    document_ids: tuple[int, ...]
    detail: str


@dataclass
class VersionResult:
    superseded_by: dict[int, int] = field(default_factory=dict)
    reasons: dict[int, str] = field(default_factory=dict)
    review: list[ReviewItem] = field(default_factory=list)


@dataclass(frozen=True)
class Decision:
    """Yetkili birimin onayladığı karar: `document_ids` içinden yalnızca `keep` geçerlidir."""

    document_ids: frozenset[int]
    keep: frozenset[int]


def document_type(title: str) -> str:
    lowered = turkish_lower(title)
    if "değişiklik yapılmasına dair yönetmelik" in lowered:
        return "Değişiklik Yönetmeliği"
    found = [(lowered.rfind(key), label) for key, label in DOCUMENT_TYPES if key in lowered]
    return max(found)[1] if found else "Diğer"


def title_key(title: str) -> str:
    """Yazım farklarını ("ÖN LİSANS"/"ÖNLİSANS", parantezli notlar) yok sayan başlık anahtarı."""
    without_notes = re.sub(r"\([^)]*\)", " ", title)
    tokens = words(without_notes)
    if tokens[:1] == ["fırat"]:
        tokens = tokens[2:]
    return "".join(tokens)


def load_decisions(path: Path) -> list[Decision]:
    if not path.exists():
        return []
    items = json.loads(path.read_text(encoding="utf-8"))["decisions"]
    decisions = [Decision(frozenset(i["document_ids"]), frozenset(i["keep"])) for i in items]
    for decision in decisions:
        if not decision.keep or not decision.keep <= decision.document_ids:
            raise ValueError(f"Geçersiz sürüm kararı: {sorted(decision.document_ids)}")
    return decisions


def resolve_versions(documents: list[VersionCandidate], decisions: list[Decision] = ()) -> VersionResult:
    result = VersionResult()
    by_id = {doc.id: doc for doc in documents}
    _apply_decisions(decisions, by_id, result)
    decided = [d.document_ids for d in decisions]

    def is_decided(*ids: int) -> bool:
        return any(set(ids) <= group for group in decided)

    _resolve_same_titles(documents, is_decided, result)
    active = [doc for doc in documents if doc.id not in result.superseded_by]
    _flag_repeal_clauses(active, is_decided, result)
    _flag_similar(documents, is_decided, result)
    for doc in active:
        if is_decided(doc.id):
            continue
        if any("yürürlükten kaldırılan" in turkish_lower(c) for c in doc.categories):
            detail = "Durumu yürürlükte, kategorisi ise “Yürürlükten Kaldırılan”."
            result.review.append(ReviewItem("durum_celiskisi", (doc.id,), detail))
        if document_type(doc.title) == "Değişiklik Yönetmeliği":
            base = title_key(re.split(r"DE\s+DEĞİŞİKLİK|DA\s+DEĞİŞİKLİK", doc.title)[0])
            if not any(title_key(other.title) == base.removesuffix("n") for other in active):
                detail = "Değişiklik yapan metin yürürlükte, değiştirdiği ana metin listede yok."
                result.review.append(ReviewItem("ana_metin_eksik", (doc.id,), detail))
    return result


def _apply_decisions(decisions, by_id: dict[int, VersionCandidate], result: VersionResult) -> None:
    for decision in decisions:
        kept = [by_id[i] for i in decision.keep if i in by_id]
        if not kept:
            continue
        newest = max(kept, key=lambda d: (d.effective_date or date.min, d.id))
        for doc_id in (decision.document_ids - decision.keep) & by_id.keys():
            result.superseded_by[doc_id] = newest.id
            result.reasons[doc_id] = "onaylanmış karar"


def _resolve_same_titles(documents, is_decided, result: VersionResult) -> None:
    groups: dict[tuple[str, str], list[VersionCandidate]] = defaultdict(list)
    for doc in documents:
        if doc.id not in result.superseded_by:
            groups[document_type(doc.title), title_key(doc.title)].append(doc)
    for group in groups.values():
        if len(group) < 2 or is_decided(*(d.id for d in group)):
            continue
        ids = tuple(sorted(d.id for d in group))
        dated = sorted(group, key=lambda d: d.effective_date or date.min, reverse=True)
        newest, runner_up = dated[0], dated[1]
        if newest.effective_date is None or newest.effective_date == runner_up.effective_date:
            detail = "Başlıklar aynı, tarihler hangisinin yeni olduğunu göstermiyor."
            result.review.append(ReviewItem("tarih_belirsiz", ids, detail))
            continue
        for older in dated[1:]:
            result.superseded_by[older.id] = newest.id
            result.reasons[older.id] = "aynı başlık, daha eski tarih"


def _shingles(text: str) -> set[tuple[str, ...]]:
    tokens = words(text)
    return set(zip(*(tokens[i:] for i in range(SHINGLE)), strict=False))


def _title_contains(left: str, right: str) -> bool:
    """Bir başlığın ayırt edici kelimelerinin tümü diğerinde de geçiyor mu?"""
    a, b = (set(words(re.sub(r"\([^)]*\)", " ", t))) - GENERIC_TITLE_WORDS for t in (left, right))
    smaller, larger = sorted((a, b), key=len)
    return document_type(left) == document_type(right) and len(smaller) >= 2 and smaller <= larger


def _needs_comparison(left, right, superseded_by: dict[int, int]) -> bool:
    removed = [doc for doc in (left, right) if doc.id in superseded_by]
    if len(removed) != 1:
        return not removed
    old = removed[0]
    active = right if old is left else left
    return (active.effective_date or date.min) <= (old.effective_date or date.min)


def _flag_similar(documents, is_decided, result: VersionResult) -> None:
    """Benzer belgeleri işaretler.

    Aramadan çıkarılmış bir belgeye benzeyen ve ondan daha yeni olmayan belge de işaretlenir;
    aksi hâlde eski bir metin, eşi çıkarıldığı anda gözden kaçar.
    """
    shingles = {doc.id: _shingles(doc.text) for doc in documents}
    already = {item.document_ids for item in result.review}
    for left, right in combinations(documents, 2):
        ids = tuple(sorted((left.id, right.id)))
        if ids in already or is_decided(*ids) or not _needs_comparison(left, right, result.superseded_by):
            continue
        a, b = shingles[left.id], shingles[right.id]
        smaller = min(len(a), len(b))
        overlap = len(a & b) / smaller if smaller >= MIN_SHINGLES else 0.0
        similarity = 0.0
        contained = _title_contains(left.title, right.title)
        if document_type(left.title) == document_type(right.title):
            similarity = fuzz.ratio(title_key(left.title), title_key(right.title))
        if overlap >= CONTENT_OVERLAP or similarity >= TITLE_SIMILARITY or contained:
            detail = f"Metin örtüşmesi %{overlap * 100:.0f}, başlık benzerliği %{similarity:.0f}."
            result.review.append(ReviewItem("benzer_belge", ids, detail))


def _repeal_sentences(text: str) -> list[str]:
    flat = " ".join(text.split())
    sentences = []
    for verb in REPEAL_VERB.finditer(flat):
        window = flat[max(0, verb.start() - REPEAL_WINDOW) : verb.start()]
        starts = [m.end() for m in SENTENCE_START.finditer(window)]
        sentences.append(window[starts[-1] if starts else 0 :])
    return sentences


def _flag_repeal_clauses(documents, is_decided, result: VersionResult) -> None:
    """Bir belgenin yürürlükten kaldırdığını yazdığı ama hâlâ listede olan belgeleri bulur."""
    for doc in documents:
        sentences = [(s, "".join(words(s))) for s in _repeal_sentences(doc.text)]
        for other in documents if sentences else ():
            name = title_key(other.title)
            if other.id == doc.id or len(name) < MIN_REPEALED_TITLE or is_decided(doc.id, other.id):
                continue
            if (other.effective_date or date.min) > (doc.effective_date or date.max):
                continue  # kaldırılan metin, listedekinin daha eski bir sürümüdür
            for sentence, sentence_key in sentences:
                if len(sentence_key) < len(name) * 0.9:
                    continue
                if fuzz.partial_ratio(name, sentence_key) >= REPEAL_TITLE_SIMILARITY:
                    detail = f"{doc.id} numaralı belgedeki kaldırma hükmü: “{sentence.strip()} …”"
                    ids = tuple(sorted((doc.id, other.id)))
                    result.review.append(ReviewItem("kaldirma_hukmu", ids, detail))
                    break
