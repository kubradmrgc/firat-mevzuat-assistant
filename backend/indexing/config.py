from pathlib import Path

from ingestion.config import Settings


class IndexSettings(Settings):
    ollama_url: str = "http://127.0.0.1:11434"
    embedding_model: str = "bge-m3"
    embedding_batch_size: int = 16
    embedding_timeout_seconds: float = 600
    # Boşsa Qdrant sunucusu yerine data/qdrant klasörü kullanılır.
    qdrant_url: str = ""
    qdrant_alias: str = "mevzuat"

    @property
    def qdrant_path(self) -> Path:
        return self.data_path / "qdrant"

    @property
    def embedding_cache_path(self) -> Path:
        return self.data_path / "embeddings.sqlite3"
