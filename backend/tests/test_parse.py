from datetime import date

import pymupdf
import pytest

from ingestion.config import PROJECT_ROOT
from ingestion.models import ParsedPage
from ingestion.parse import PdfParser, parse_header, remove_running_lines
from ingestion.textnorm import clean_text, join_hyphenated_lines, turkish_lower, unreadable_ratio

from .conftest import make_pdf, squash

TESSDATA = PROJECT_ROOT / "tessdata"


def test_turkish_case_folding():
    assert turkish_lower("IĞDIR İLİ") == "ığdır ili"


def test_symbols_and_math_letters_are_readable():
    assert clean_text("\uf076  Madde\u00a0\u00ad1 𝐴𝑁𝑂") == "• Madde 1 ANO"


def test_broken_turkish_letters_are_repaired():
    assert clean_text("BEġĠNCĠ BÖLÜM kaldırılmıĢtır") == "BEŞİNCİ BÖLÜM kaldırılmıştır"


def test_text_layer_of_control_codes_counts_as_unreadable():
    """176 numaralı belgenin metin katmanı var ama okunamıyor; OCR'a gitmeli."""
    assert unreadable_ratio("{|}~\x7f\x80~\x81\x82\x83\x82}") > 0.05
    assert unreadable_ratio("Madde 1 – Öğrenci") == 0


def test_line_hyphens_respect_turkish_compounds():
    text = "eğitim-\nöğretim ve yürü-\ntülen işler"
    assert join_hyphenated_lines(text, {"yürütülen"}) == "eğitim-öğretim ve yürütülen işler"


def test_header_box_fields():
    header = parse_header(
        "Senato Karar No: 2023-2024/21.6\nİlk Yayın Tarihi:\nRevizyon Tarihi: 15.01.2026\n"
        "Revizyon No: 2025-2026/6.7"
    )
    assert header.senate_decision_no == "2023-2024/21.6"
    assert header.first_published is None
    assert header.revision_date == date(2026, 1, 15)


def test_empty_header_field_does_not_take_next_line():
    assert parse_header("Revizyon No:\nSayfa: 1/6").revision_no is None


def test_running_lines_removed_but_articles_kept():
    pages = [
        ParsedPage(i, f"Yurt Yönergesi\nMADDE {i}- metin {'abcd'[i]}\nson\n{i}/3", "text") for i in (1, 2, 3)
    ]
    for page in pages:
        page.text = page.text.replace("son", f"kapanış {'xyzw'[page.number]}")
    remove_running_lines(pages)
    assert pages[0].text.startswith("MADDE 1- metin b")
    assert "Yurt Yönergesi" not in pages[1].text
    assert "3/3" not in pages[2].text


def test_repeated_article_openings_are_not_treated_as_running_lines():
    """Her sayfası "MADDE n-" ile başlayan belgede madde başlıkları silinmemeli."""
    pages = [
        ParsedPage(i, f"MADDE {i}-\n{'abcd'[i] * 5}\n{'efgh'[i] * 5}\n{'klmn'[i] * 5}", "text")
        for i in (1, 2, 3)
    ]
    remove_running_lines(pages)
    assert [p.text.split("\n")[0] for p in pages] == ["MADDE 1-", "MADDE 2-", "MADDE 3-"]


def test_page_numbers_follow_the_pdf(tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(make_pdf("Birinci sayfa " * 10, "", "Üçüncü sayfa ğüşıöç " * 10))
    parsed = PdfParser(TESSDATA).parse(path)
    assert [(p.number, p.method) for p in parsed.pages] == [(1, "text"), (2, "blank"), (3, "text")]
    assert "Üçüncü sayfa ğüşıöç" in squash(parsed.pages[2].text)


@pytest.mark.skipif(not (TESSDATA / "tur.traineddata").exists(), reason="OCR dil dosyası yok")
def test_scanned_page_is_read_with_ocr(tmp_path):
    source = pymupdf.open(stream=make_pdf("Öğrenci danışmanlığı yönergesi uygulama esasları"), filetype="pdf")
    scan = pymupdf.open()
    scan.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), pixmap=source[0].get_pixmap(dpi=200))
    path = tmp_path / "scan.pdf"
    path.write_bytes(scan.tobytes())
    page = PdfParser(TESSDATA).parse(path).pages[0]
    assert page.method == "ocr"
    assert "yönergesi" in page.text
