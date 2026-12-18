"""Asistanı bütün bağımlılıklarıyla kurar; komut satırı ve API aynı kurulumu kullanır."""

from indexing.embed import OllamaEmbedder
from indexing.index import open_client
from ingestion.store import Registry
from retrieval.search import Hit, Retriever

from .answer import Answer, Assistant
from .config import AnswerSettings
from .conflicts import load_conflicts
from .llm import create_model
from .pages import PageFinder


class Runtime:
    """SQLite bağlantıları açıldıkları iş parçacığında kullanılır; API bunu tek iş parçacığında açar."""

    def __init__(self, settings: AnswerSettings):
        self._client = open_client(settings)
        self._registry = Registry(settings.db_path)
        try:
            embedder = OllamaEmbedder(
                settings.ollama_url,
                settings.embedding_model,
                settings.embedding_timeout_seconds,
                use_gpu=settings.query_embedding_on_gpu,
            )
            self.retriever = Retriever(self._client, embedder, settings)
            self.model = create_model(settings)
            self.assistant = Assistant(
                self.retriever,
                self.model,
                load_conflicts(settings.conflicts_file),
                PageFinder(self._registry),
            )
            self.model_name = f"{settings.llm_provider}/{settings.llm_model}"
            self.documents = len(self._registry.searchable())
        except Exception:
            self.close()
            raise

    def search(self, question: str) -> list[Hit]:
        return self.retriever.search(question)

    def answer_from(self, question: str, hits: list[Hit]) -> Answer:
        return self.assistant.answer_from(question, hits)

    def close(self) -> None:
        self._registry.close()
        self._client.close()
