import json
from datetime import date

import pytest

from ingestion.versioning import Decision, VersionCandidate, document_type, load_decisions, resolve_versions


def doc(doc_id, title, published=None, text="", revision=None, categories=()):
    return VersionCandidate(doc_id, title, text, published, revision, categories)


def unique_text(marker):
    return " ".join(f"{marker}{i}" for i in range(200))


def reasons(result):
    return [(item.reason, item.document_ids) for item in result.review]


def test_newest_same_title_wins_despite_spelling_differences():
    result = resolve_versions(
        [
            doc(1, "FIRAT ÜNİVERSİTESİ ÖNLİSANS VE LİSANS EĞİTİM-ÖĞRETİM YÖNETMELİĞİ", date(2013, 7, 3)),
            doc(2, "FIRAT ÜNİVERSİTESİ ÖN LİSANS VE LİSANS EĞİTİM-ÖĞRETİM YÖNETMELİĞİ", date(2024, 5, 15)),
        ]
    )
    assert result.superseded_by == {1: 2}
    assert result.review == []


def test_revision_date_counts_as_effective_date():
    result = resolve_versions(
        [
            doc(1, "YURT YÖNERGESİ", date(2020, 11, 20), revision=date(2026, 1, 1)),
            doc(2, "YURT YÖNERGESİ", date(2025, 1, 1)),
        ]
    )
    assert result.superseded_by == {2: 1}


def test_same_date_goes_to_review_and_both_stay():
    same_day = date(2021, 10, 1)
    result = resolve_versions([doc(1, "Ders Formu", same_day), doc(2, "Ders Formu", same_day)])
    assert result.superseded_by == {}
    assert reasons(result) == [("tarih_belirsiz", (1, 2))]


def test_overlapping_text_with_other_title_goes_to_review():
    text = unique_text("ortak")
    result = resolve_versions(
        [
            doc(1, "ORTAK DERS YÖNERGESİ", date(2020, 1, 1), text),
            doc(2, "SOSYAL SEÇMELİ YÖNERGESİ", date(2025, 1, 1), text),
        ]
    )
    assert result.superseded_by == {}
    assert reasons(result) == [("benzer_belge", (1, 2))]


def test_unrelated_documents_are_not_flagged():
    documents = [
        doc(1, "SU YÖNETİMİ YÖNERGESİ", text=unique_text("su")),
        doc(2, "YEMEK BURSU YÖNERGESİ", text=unique_text("yemek")),
    ]
    assert resolve_versions(documents).review == []


def test_repeal_clause_naming_listed_document_is_flagged():
    clause = (
        "Bu Yönergenin yürürlüğe girmesiyle “Fırat Üniversitesi Sınav Esasları” yürürlükten kaldırılmıştır."
    )
    result = resolve_versions(
        [doc(1, "FIRAT ÜNİVERSİTESİ SINAV ESASLARI"), doc(2, "LİSANSÜSTÜ YÖNERGESİ", text=clause)]
    )
    assert reasons(result) == [("kaldirma_hukmu", (1, 2))]


def test_repeal_clause_without_quotes_is_flagged():
    """Gerçek örnek: 276 numaralı Erasmus yönergesi 205'i tırnaksız anarak kaldırıyor."""
    clause = (
        "(2) Bu Yönergenin yürürlüğe girdiği tarihte, 30.03.2015 tarih ve 2014-2015/10.8 sayılı "
        "Senato kararı ile yürürlükte bulunan Fırat Üniversitesi Avrupa Birliği Eğitim ve Gençlik "
        "Programları Erasmus+ Değişimi Yönergesi yürürlükten kalkar."
    )
    old = doc(
        205, "FIRAT ÜNİVERSİTESİ AVRUPA BİRLİĞİ EĞİTİM VE GENÇLİK PROGRAMLARI ERASMUS+DEĞİŞİMİ YÖNERGESİ"
    )
    result = resolve_versions([old, doc(276, "ERASMUS+ KOORDİNATÖRLÜĞÜ YÖNERGESİ", text=clause)])
    assert reasons(result) == [("kaldirma_hukmu", (205, 276))]


def test_repeal_of_an_earlier_version_does_not_flag_the_newer_one():
    """99, Yabancı Dil Yönetmeliğinin 2022 sürümünü kaldırıyor; listedeki 98 ise 2025 tarihli."""
    clause = "09/05/2022 tarihli Fırat Üniversitesi Yabancı Dil Yönetmeliği yürürlükten kaldırılmıştır."
    documents = [
        doc(98, "FIRAT ÜNİVERSİTESİ YABANCI DİL YÖNETMELİĞİ", date(2025, 8, 15)),
        doc(99, "HAZIRLIK SINIFLARI YÖNERGESİ", date(2025, 8, 6), clause),
    ]
    assert resolve_versions(documents).review == []


def test_title_contained_in_another_goes_to_review():
    documents = [
        doc(1, "PEDAGOJİK FORMASYON EĞİTİMİ YÖNERGESİ", date(2020, 1, 1)),
        doc(2, "LİSANS ÖĞRENCİLERİNİN PEDAGOJİK FORMASYON EĞİTİMİ YÖNERGESİ", date(2024, 1, 1)),
    ]
    assert reasons(resolve_versions(documents)) == [("benzer_belge", (1, 2))]


def test_amendment_without_base_text_is_flagged():
    amendment = doc(1, "FIRAT ÜNİVERSİTESİ SINAV YÖNETMELİĞİNDE DEĞİŞİKLİK YAPILMASINA DAİR YÖNETMELİK")
    assert reasons(resolve_versions([amendment])) == [("ana_metin_eksik", (1,))]
    base = doc(2, "FIRAT ÜNİVERSİTESİ SINAV YÖNETMELİĞİ")
    assert resolve_versions([amendment, base]).review == []


def test_published_document_in_repealed_category_is_flagged():
    flagged = doc(1, "E-SÖZLÜ ESASLARI", categories=("Yürürlükten Kaldırılanlar",))
    assert reasons(resolve_versions([flagged])) == [("durum_celiskisi", (1,))]


def test_approved_decision_overrides_dates_and_closes_review():
    day = date(2021, 1, 1)
    decision = Decision(frozenset({1, 2}), frozenset({1}))
    result = resolve_versions([doc(1, "Form", day), doc(2, "Form", day)], [decision])
    assert result.superseded_by == {2: 1}
    assert result.review == []


def test_decision_must_keep_a_listed_document(tmp_path):
    path = tmp_path / "decisions.json"
    path.write_text(json.dumps({"decisions": [{"document_ids": [1, 2], "keep": [3]}]}))
    with pytest.raises(ValueError):
        load_decisions(path)


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("LİSANSÜSTÜ SINAV YÖNETMELİĞİ’NE AİT SENATO ESASLARI", "Usul ve Esaslar"),
        ("YURT YÖNERGESİ", "Yönerge"),
        ("X YÖNETMELİĞİNDE DEĞİŞİKLİK YAPILMASINA DAİR YÖNETMELİK", "Değişiklik Yönetmeliği"),
        ("Ders İzlencesi Formu", "Form"),
    ],
)
def test_document_type(title, expected):
    assert document_type(title) == expected


def test_older_document_similar_to_a_removed_one_stays_in_review():
    """Gerçek örnek: 159 çıkarılınca ona benzeyen 227 (2022) gözden kaçmamalı."""
    documents = [
        doc(159, "DIŞ İLİŞKİLER BİRİMİ YÖNERGESİ", date(2023, 8, 11)),
        doc(227, "DIŞ İLİŞKİLER VE TANITIM BİRİMİ YÖNERGESİ", date(2022, 2, 24)),
        doc(259, "ULUSLARARASILAŞMA YÖNERGESİ", date(2026, 3, 11)),
    ]
    result = resolve_versions(documents, [Decision(frozenset({159, 259}), frozenset({259}))])
    assert result.superseded_by == {159: 259}
    assert reasons(result) == [("benzer_belge", (159, 227))]
