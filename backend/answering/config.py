from pathlib import Path
from typing import Literal

from pydantic import SecretStr

from retrieval.config import SearchSettings


class AnswerSettings(SearchSettings):
    llm_provider: Literal["ollama", "gemini", "groq", "openai", "anthropic"] = "ollama"
    llm_model: str = "qwen2.5:7b-instruct-q4_K_M"
    llm_api_key: SecretStr = SecretStr("")
    # Boşsa sağlayıcının kendi adresi kullanılır; "openai" uyumlu başka bir sunucu için zorunludur.
    llm_base_url: str = ""
    llm_timeout_seconds: float = 300
    llm_max_tokens: int = 1024
    # Yalnızca Ollama: istem bu sınırı aşarsa baştan kesilir, SEARCH_LIMIT artarsa bunu da artırın.
    llm_context_tokens: int = 8192
    # Ekran kartına konacak katman sayısı; boşsa Ollama seçer. 99: hepsi (kart belleği yetmezse hata verir).
    llm_gpu_layers: int | None = None
    # Kapalıyken soru vektörü işlemcide hesaplanır; küçük ekran kartı dil modeline kalır.
    query_embedding_on_gpu: bool = False
    conflicts_path: Path = Path("config/conflicts.json")

    @property
    def conflicts_file(self) -> Path:
        return self._resolve(self.conflicts_path)
