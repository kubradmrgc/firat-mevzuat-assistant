"""Metinleri vektöre çevirir. Sağlayıcı `Embedder` arayüzünün arkasında kalır."""

import array
import hashlib
import logging
import sqlite3
from pathlib import Path
from typing import Protocol

import httpx

log = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    pass


class Embedder(Protocol):
    model_id: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaEmbedder:
    def __init__(
        self,
        url: str,
        model: str,
        timeout: float,
        transport: httpx.BaseTransport | None = None,
        use_gpu: bool = True,
    ):
        self._model = model
        self._options = {} if use_gpu else {"num_gpu": 0}
        self._client = httpx.Client(base_url=url, timeout=timeout, transport=transport)
        self.model_id = f"ollama/{model}@{self._digest()}"

    def _digest(self) -> str:
        """Model güncellenirse eski vektörlerle karışmaması için içerik özeti kimliğe girer."""
        try:
            response = self._client.get("/api/tags").raise_for_status()
        except httpx.HTTPError as error:
            raise EmbeddingError(f"Ollama'ya ulaşılamadı ({self._client.base_url}): {error}") from error
        for model in response.json()["models"]:
            if model["name"].removesuffix(":latest") == self._model.removesuffix(":latest"):
                return model["digest"][:12]
        raise EmbeddingError(f"'{self._model}' modeli yok. Önce çalıştırın: ollama pull {self._model}")

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            # truncate=False: sığmayan metin sessizce kesilmesin, hata versin.
            body = {"model": self._model, "input": texts, "truncate": False, "options": self._options}
            response = self._client.post("/api/embed", json=body).raise_for_status()
        except httpx.HTTPStatusError as error:
            raise EmbeddingError(f"Ollama hatası: {error.response.text[:300]}") from error
        except httpx.HTTPError as error:
            raise EmbeddingError(f"Ollama yanıt vermedi: {error}") from error
        vectors = response.json()["embeddings"]
        if len(vectors) != len(texts):
            raise EmbeddingError(f"{len(texts)} metne karşılık {len(vectors)} vektör geldi")
        return vectors


class CachedEmbedder:
    """Vektörleri diskte saklar; yarıda kalan indeksleme kaldığı yerden sürer."""

    def __init__(self, inner: Embedder, path: Path, batch_size: int):
        self._inner = inner
        self._batch_size = batch_size
        self.model_id = inner.model_id
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS vectors (model TEXT, text_sha TEXT, vector BLOB, "
            "PRIMARY KEY (model, text_sha)) WITHOUT ROWID"
        )

    def close(self) -> None:
        self._db.close()

    def embed(self, texts: list[str]) -> list[list[float]]:
        keys = [hashlib.sha256(text.encode()).hexdigest() for text in texts]
        missing = list(
            {key: text for key, text in zip(keys, texts, strict=True) if not self._get(key)}.items()
        )
        for start in range(0, len(missing), self._batch_size):
            batch = missing[start : start + self._batch_size]
            vectors = self._inner.embed([text for _, text in batch])
            with self._db:
                self._db.executemany(
                    "INSERT OR REPLACE INTO vectors VALUES (?, ?, ?)",
                    [
                        (self.model_id, key, array.array("f", vector).tobytes())
                        for (key, _), vector in zip(batch, vectors, strict=True)
                    ],
                )
            done = start + len(batch)
            if done % (self._batch_size * 20) == 0 or done == len(missing):
                log.info("%d/%d metin vektöre çevrildi", done, len(missing))
        return [self._get(key) for key in keys]

    def _get(self, key: str) -> list[float] | None:
        row = self._db.execute(
            "SELECT vector FROM vectors WHERE model = ? AND text_sha = ?", (self.model_id, key)
        ).fetchone()
        return array.array("f", row[0]).tolist() if row else None
