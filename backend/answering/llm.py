"""Dil modeli sağlayıcıları. Hepsi aynı işi yapar: verilen şemaya uygun tek bir JSON nesnesi döndürür."""

import json
from typing import Protocol

import httpx

from .config import AnswerSettings

BASE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
}


CLAUDE_MIN_TOKENS = 8000


class ModelError(RuntimeError):
    pass


class IncompleteReply(ModelError):
    """Yanıt token sınırında kesildi."""


class ChatModel(Protocol):
    name: str

    def complete(self, system: str, user: str, schema: dict) -> dict: ...


class OllamaModel:
    def __init__(self, settings: AnswerSettings, transport: httpx.BaseTransport | None = None):
        self.name = f"ollama/{settings.llm_model}"
        self._model = settings.llm_model
        self._options = {
            "temperature": 0,
            "seed": 0,
            "num_ctx": settings.llm_context_tokens,
            "num_predict": settings.llm_max_tokens,
        }
        if settings.llm_gpu_layers is not None:
            self._options["num_gpu"] = settings.llm_gpu_layers
        self._client = httpx.Client(
            base_url=settings.llm_base_url or settings.ollama_url,
            timeout=settings.llm_timeout_seconds,
            transport=transport,
        )

    def complete(self, system: str, user: str, schema: dict) -> dict:
        body = {
            "model": self._model,
            "messages": _messages(system, user),
            "format": schema,
            "stream": False,
            "options": self._options,
        }
        reply = _post(self._client, "/api/chat", body)
        if reply.get("done_reason") == "length":
            raise IncompleteReply(
                "Model yanıtı tamamlayamadı (LLM_MAX_TOKENS veya LLM_CONTEXT_TOKENS yetersiz)"
            )
        return _parse(reply["message"]["content"])


class OpenAICompatibleModel:
    """Gemini, Groq ve OpenAI biçimini destekleyen diğer sunucular."""

    def __init__(self, settings: AnswerSettings, transport: httpx.BaseTransport | None = None):
        base_url = settings.llm_base_url or BASE_URLS.get(settings.llm_provider)
        if not base_url:
            raise ModelError("LLM_PROVIDER=openai için LLM_BASE_URL gerekli")
        self.name = f"{settings.llm_provider}/{settings.llm_model}"
        self._model = settings.llm_model
        self._max_tokens = settings.llm_max_tokens
        key = settings.llm_api_key.get_secret_value()
        self._client = httpx.Client(
            base_url=base_url,
            timeout=settings.llm_timeout_seconds,
            transport=transport,
            headers={"Authorization": f"Bearer {key}"} if key else {},
        )

    def complete(self, system: str, user: str, schema: dict) -> dict:
        body = {
            "model": self._model,
            "messages": _messages(system, user),
            "temperature": 0,
            "max_tokens": self._max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "yanit", "strict": True, "schema": schema},
            },
        }
        choice = _post(self._client, "/chat/completions", body)["choices"][0]
        if choice.get("finish_reason") == "length":
            raise IncompleteReply("Model yanıtı tamamlayamadı (LLM_MAX_TOKENS yetersiz)")
        return _parse(choice["message"]["content"])


class AnthropicModel:
    def __init__(self, settings: AnswerSettings, http_client=None):
        try:
            import anthropic
        except ImportError as error:
            raise ModelError("Claude için önce: uv sync --project backend --extra claude") from error
        self._errors = anthropic.AnthropicError
        self.name = f"anthropic/{settings.llm_model}"
        self._model = settings.llm_model
        # Claude'un düşünme belirteçleri de bu sınıra sayılır;
        # yerel model için yeten 1024 burada yanıtı keser.
        self._max_tokens = max(settings.llm_max_tokens, CLAUDE_MIN_TOKENS)
        # Anahtar boşsa SDK, ortam değişkenini veya `ant auth login` oturumunu kullanır.
        self._client = anthropic.Anthropic(
            api_key=settings.llm_api_key.get_secret_value() or None,
            timeout=settings.llm_timeout_seconds,
            http_client=http_client,
        )

    def complete(self, system: str, user: str, schema: dict) -> dict:
        try:
            reply = self._client.beta.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
                # Güvenlik süzgeci yanlışlıkla takılırsa istek Anthropic'in seçtiği yedek modele gider.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except self._errors as error:
            raise ModelError(f"Claude hatası: {error}") from error
        if reply.stop_reason == "max_tokens":
            raise IncompleteReply(f"Claude yanıtı {self._max_tokens} belirteçte kesildi (LLM_MAX_TOKENS)")
        if reply.stop_reason == "refusal":
            raise ModelError("Claude isteği güvenlik süzgecine takıldı ve yanıt vermedi")
        if reply.stop_reason != "end_turn":
            raise ModelError(f"Claude yanıtı tamamlanmadı: {reply.stop_reason}")
        return _parse("".join(block.text for block in reply.content if block.type == "text"))


def create_model(settings: AnswerSettings) -> ChatModel:
    if settings.llm_provider in BASE_URLS and not settings.llm_api_key.get_secret_value():
        raise ModelError(f"LLM_PROVIDER={settings.llm_provider} için .env dosyasında LLM_API_KEY gerekli")
    if settings.llm_provider == "ollama":
        return OllamaModel(settings)
    if settings.llm_provider == "anthropic":
        return AnthropicModel(settings)
    return OpenAICompatibleModel(settings)


def _messages(system: str, user: str) -> list[dict]:
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _post(client: httpx.Client, path: str, body: dict) -> dict:
    try:
        return client.post(path, json=body).raise_for_status().json()
    except httpx.HTTPStatusError as error:
        raise ModelError(f"Model hatası {error.response.status_code}: {error.response.text[:300]}") from error
    except httpx.HTTPError as error:
        raise ModelError(f"Modele ulaşılamadı ({client.base_url}): {error}") from error


def _parse(text: str | None) -> dict:
    try:
        reply = json.loads(text or "")
    except json.JSONDecodeError as error:
        raise ModelError(f"Model geçerli JSON döndürmedi: {(text or '')[:200]!r}") from error
    if not isinstance(reply, dict):
        raise ModelError("Model beklenen biçimde yanıt vermedi")
    return reply
