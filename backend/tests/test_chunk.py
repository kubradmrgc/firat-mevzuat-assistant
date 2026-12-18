from indexing.chunk import MAX_CHARS, chunk_document
from ingestion.models import ParsedPage

TITLE = "FIRAT ÜNİVERSİTESİ DENEME YÖNERGESİ"


def page(number, text, tables=()):
    return ParsedPage(number=number, text=text, method="text", tables=list(tables))


def chunks(*pages, title=TITLE):
    return chunk_document(1, "a" * 64, title, list(pages))


BASIC = """FIRAT ÜNİVERSİTESİ DENEME YÖNERGESİ
BİRİNCİ BÖLÜM
Başlangıç Hükümleri
Amaç
MADDE 1- (1) Bu Yönergenin amacı denemektir.
Tanımlar
MADDE 2- (1) Bu Yönergede geçen;
a) Rektör: Rektörü,
b) Senato: Senatoyu,
ifade eder.
Yürürlük
MADDE 3- (1) Bu Yönerge kabul edildiği tarihte yürürlüğe girer.
"""


def test_articles_carry_label_heading_chapter_and_page():
    first, second, third = chunks(page(1, BASIC))
    assert (first.label, first.heading) == ("Madde 1", "Amaç")
    assert first.chapter == "BİRİNCİ BÖLÜM Başlangıç Hükümleri"
    assert first.context == f"{TITLE} > BİRİNCİ BÖLÜM Başlangıç Hükümleri > Madde 1 – Amaç"
    assert first.text == "(1) Bu Yönergenin amacı denemektir."
    assert "Yürürlük" not in second.text and third.heading == "Yürürlük"


def test_long_article_splits_at_paragraphs_and_keeps_numbers():
    body = "\n".join(f"({n}) {'Öğrenci dersi alır. ' * 25}" for n in range(1, 7))
    text = BASIC.replace("(1) Bu Yönergenin amacı denemektir.", body)
    parts = [c for c in chunks(page(1, text)) if c.label == "Madde 1"]
    assert [c.paragraphs for c in parts] == ["1-2", "3-4", "5-6"]
    assert all(c.text.startswith("(") and len(c.text) <= MAX_CHARS for c in parts)


def test_split_clauses_repeat_the_lead_sentence():
    clauses = "\n".join(f"{letter}) {'Tanım metni. ' * 30}" for letter in "abcdef")
    text = BASIC.replace("a) Rektör: Rektörü,", clauses)
    parts = [c for c in chunks(page(1, text)) if c.label == "Madde 2"]
    assert len(parts) > 1
    assert all(c.text.startswith("(1) Bu Yönergede geçen;") for c in parts)


def test_quoted_article_stays_inside_the_amending_article():
    """Gerçek örnek: 82 numaralı değişiklik yönetmeliği."""
    text = BASIC.replace(
        "(1) Bu Yönergenin amacı denemektir.",
        "Yönetmeliğin 5 inci maddesi şöyle değiştirilmiştir.\n“MADDE 5- (1) Programlar tezlidir.”",
    )
    result = chunks(page(1, text))
    assert [c.label for c in result] == ["Madde 1", "Madde 2", "Madde 3"]
    assert "“MADDE 5- (1) Programlar tezlidir.”" in result[0].text


def test_document_quoting_a_single_law_article_is_not_article_based():
    """Gerçek örnek: 201 yalnızca başka bir kanunun 105. maddesini alıntılıyor."""
    text = "Giriş\nBu esaslar soruşturmayı anlatır.\nMadde 105 – Kanun hükmü böyledir."
    assert [c.label for c in chunks(page(1, text))] == [""]


def test_amendment_note_is_not_a_heading():
    text = BASIC.replace("MADDE 1- (1)", "MADDE 1- (Değişik; Senato Kararı) (1)")
    first = chunks(page(1, text))[0]
    assert first.heading == "Amaç" and first.text.startswith("(Değişik; Senato Kararı)")
    assert first.paragraphs == "1"


def test_article_word_at_line_end_is_recognised():
    """Gerçek örnek: 236'da "MADDE" satır sonunda, "6-" sonraki satırda kalmış."""
    text = BASIC.replace("Tanımlar\nMADDE 2-", "Tanımlar MADDE\n2-")
    result = chunks(page(1, text))
    assert [c.label for c in result] == ["Madde 1", "Madde 2", "Madde 3"]


def test_long_annex_chunks_point_to_their_own_pages():
    def rows(start):
        return "\n".join(f"A{n} yayın faaliyeti için verilen puan {n}" for n in range(start, start + 60))

    result = chunks(
        page(1, BASIC), page(2, f"EK-1. PUAN TABLOSU\n{rows(1)}"), page(3, rows(61)), page(4, rows(121))
    )
    annex = [c for c in result if c.kind == "annex"]
    assert {c.label for c in annex} == {"Ek-1"}
    assert max(c.page_end - c.page_start for c in annex) <= 1
    assert annex[-1].page_start >= 3
    assert "\nA5 " in annex[0].text


def test_table_belongs_to_the_article_that_contains_it():
    table = (
        "Puan | Harf\n90 ile 100 arası alınan notlar | AA\n80 ile 89 arası alınan notlar | BA\n"
        + "70 ile 79 arası alınan notlar | BB\n60 ile 69 arası alınan notlar | CC"
    )
    body = table.replace(" | ", " ")
    text = BASIC.replace("(1) Bu Yönergenin amacı denemektir.", f"(1) Notlar şöyledir:\n{body}")
    result = chunks(page(1, text, [table]))
    assert [c.label for c in result if c.kind == "table"] == ["Madde 1"]


def test_ids_are_stable_and_unique():
    first, again = chunks(page(1, BASIC)), chunks(page(1, BASIC))
    assert [c.id for c in first] == [c.id for c in again]
    assert len({c.id for c in first}) == 3


def test_paragraph_starting_mid_line_is_split():
    text = """MADDE 1- (1) Öğretime ara verilmesi, (2) Kayıt dondurmak için geçerli mazeretler;
a) Doğal afetler,
MADDE 2- (1) Kanunun 7. maddesinin d (2) fıkrası ile bir (1) şube müdürü saklıdır.
MADDE 3- (1) Yürürlük.
"""
    by_label = {c.label: c for c in chunks(page(1, text))}
    assert by_label["Madde 1"].text.startswith("(1) Öğretime ara verilmesi,\n(2) Kayıt dondurmak")
    assert by_label["Madde 1"].paragraphs == "1-2"
    assert "\n" not in by_label["Madde 2"].text  # atıflar bölünmez


def test_table_of_contents_before_the_first_article_is_dropped():
    contents = "İÇİNDEKİLER\nBirinci Bölüm.......... 1\nAmaç......... 1\nTanımlar ...... 2\nYürürlük ...... 3"
    form = "Adı Soyadı: ..........\nNumarası: .........\nİmza: ........\nTarih: ......."
    result = chunks(page(1, contents), page(2, BASIC), page(3, form))
    assert not any("İÇİNDEKİLER" in c.text for c in result)
    assert result[0].page_start == 2
