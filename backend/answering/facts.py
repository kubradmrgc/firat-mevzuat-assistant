"""Yazımı ne olursa olsun sayıları karşılaştırır: “on beş (15) gün” ile “15 gün” aynıdır."""

import re

UNITS = {"bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9}
TENS = {"on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50, "altmış": 60, "yetmiş": 70, "seksen": 80}
TENS["doksan"] = 90
_NUMBER_WORD = re.compile(rf"\b(?:({'|'.join(TENS)})\s?)?({'|'.join(UNITS)})?\b(?!\w)")
_NUMBER = re.compile(r"\d+(?:[.,:]\d+)?")  # 3,00 · 2.20 · 23:30
# "5 (beş)" ve "beş (5)" yazımları, sözcükler rakama çevrilince "5 (5)" olur.
_REPEATED = re.compile(r"(\d+)\s*\(\s*\1\s*\)")


def canonical(text: str) -> str:
    """Küçük harf, tek boşluk ve rakamla yazılmış sayılar: “On beş (15) gün” → “15 gün”."""
    text = " ".join(text.replace("İ", "i").replace("I", "ı").lower().replace("\u0307", "").split())
    return _REPEATED.sub(r"\1", _NUMBER_WORD.sub(_to_digits, text))


def _to_digits(match: re.Match) -> str:
    tens, unit = match.groups()
    if not tens and not unit:
        return match.group()
    return str(TENS.get(tens, 0) + UNITS.get(unit, 0))


def numbers(text: str) -> set[str]:
    found = {f"{float(re.sub('[,:]', '.', n)):g}" for n in _NUMBER.findall(canonical(text))}
    return found - {"1"}  # "bir" çoğu zaman sayı değil, belirsizlik bildirir


def unsupported_numbers(answer: str, *sources: str) -> set[str]:
    return numbers(answer) - set().union(*(numbers(source) for source in sources))
