"""Alıntının PDF'in tam olarak hangi sayfasında başladığını bulur."""

from functools import lru_cache

from ingestion.store import Registry

from .facts import canonical

# Cümle sayfa sonunda bölünmüş olabilir; başı aranır.
PREFIX_LENGTHS = (80, 40, 20)


class PageFinder:
    def __init__(self, registry: Registry):
        self._texts = {row["id"]: (row["sha256"], row["parser_version"]) for row in registry.searchable()}
        self._registry = registry
        self._pages = lru_cache(maxsize=64)(self._load)

    def find(self, document_id: int, quote: str, first: int, last: int) -> int:
        """Bulamazsa parçanın ilk sayfasını verir."""
        if first == last or document_id not in self._texts:
            return first
        pages = self._pages(document_id)
        quote = _squash(quote)
        for length in PREFIX_LENGTHS:
            for number in range(first, last + 1):
                if quote[:length] and quote[:length] in pages.get(number, ""):
                    return number
        return first

    def _load(self, document_id: int) -> dict[int, str]:
        parsed = self._registry.get_parsed(*self._texts[document_id])
        return {page.number: _squash(page.text) for page in parsed.pages}


def _squash(text: str) -> str:
    return canonical(text).replace("-", "").replace(" ", "")
