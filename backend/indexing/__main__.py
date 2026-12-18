"""Kullanım: python -m indexing"""

import logging
import sys

from ingestion.store import Registry

from .config import IndexSettings
from .embed import CachedEmbedder, EmbeddingError, OllamaEmbedder
from .index import IndexingError, build_index, open_client


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    settings = IndexSettings()
    registry = Registry(settings.db_path)
    try:
        ollama = OllamaEmbedder(
            settings.ollama_url, settings.embedding_model, settings.embedding_timeout_seconds
        )
        embedder = CachedEmbedder(ollama, settings.embedding_cache_path, settings.embedding_batch_size)
        client = open_client(settings)
        try:
            summary = build_index(settings, registry, embedder, client)
        finally:
            client.close()
            embedder.close()
    except (EmbeddingError, IndexingError) as error:
        print(f"HATA: {error}", file=sys.stderr)
        return 1
    finally:
        registry.close()
    for name, value in vars(summary).items():
        print(f"{name:12} {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
