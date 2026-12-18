"""Türkçe metin temizliği ve karşılaştırma yardımcıları."""

import re
import unicodedata

SYMBOL_FONT = str.maketrans(
    {
        "\uf076": "•", "\uf0b7": "•", "\uf0a7": "•", "\uf0d8": "•", "\uf0fc": "✓",
        "\uf0a8": "☐", "\uf071": "☐", "\uf06f": "☐", "\uf050": " ",
        "\u00a0": " ", "\u00ad": "", "\u200b": "", "\ufeff": "",
    }
)  # fmt: skip
# Bazı PDF'lerin yazı tipi eşlemesi bozuk; bu harfler Türkçede hiç kullanılmaz.
BROKEN_LETTERS = str.maketrans({"Ģ": "ş", "ġ": "Ş", "Ġ": "İ", "Ȋ": "İ", "ϲ": "c"})
MATH_LETTERS = re.compile(r"[\U0001D400-\U0001D7FF]+")
UNREADABLE = re.compile(r"[\x00-\x08\x0e-\x1f\x7f-\x9f\ufffd\ue000-\uf8ff]")
LINE_HYPHEN = re.compile(r"(\w+)-[ \t]*\n[ \t]*(\w+)")
WORD = re.compile(r"\w+")


def turkish_lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def words(text: str) -> list[str]:
    return WORD.findall(turkish_lower(text))


def clean_text(raw: str) -> str:
    text = unicodedata.normalize("NFC", raw.translate(SYMBOL_FONT)).translate(BROKEN_LETTERS)
    text = MATH_LETTERS.sub(lambda m: unicodedata.normalize("NFKC", m.group()), text)
    lines = (re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def unreadable_ratio(text: str) -> float:
    visible = len(re.sub(r"\s", "", text))
    return len(UNREADABLE.findall(text)) / visible if visible else 0.0


def join_hyphenated_lines(text: str, vocabulary: set[str]) -> str:
    """Satır sonundaki tireyi yalnızca birleşik hâli belgede geçen kelimelerde kaldırır.

    "eğitim-öğretim" gibi tireli yazımlar korunur, "yürü-tülen" birleştirilir.
    """

    def join(match: re.Match) -> str:
        left, right = match.groups()
        merged = left + right
        return merged if turkish_lower(merged) in vocabulary else f"{left}-{right}"

    return LINE_HYPHEN.sub(join, text)
