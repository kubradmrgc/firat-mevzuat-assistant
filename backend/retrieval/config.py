from indexing.config import IndexSettings


class SearchSettings(IndexSettings):
    """Varsayılanlar `python -m evaluation` ile, yalnızca geliştirme sorularına bakılarak seçildi."""

    search_candidates: int = 40
    search_limit: int = 8
    dense_weight: float = 1.0
    bm25_weight: float = 0.35
    max_chunks_per_article: int = 2
    # En iyi benzerlik bunun altındaysa soru mevzuatla ilgisizdir; dil modeline hiç gidilmez.
    min_similarity: float = 0.50
