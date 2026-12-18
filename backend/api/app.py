"""Soru → (sıra) → arama → yanıt. Yanıt denetimden geçmeden gösterilmez; bu yüzden metin parça parça değil,
tamamlanınca tek olay olarak gelir. Bekleme sırasında arayüze hangi aşamada olunduğu bildirilir."""

import asyncio
import logging
import re
import time
from collections import OrderedDict, defaultdict, deque
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Annotated, Protocol

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel

from answering.answer import Answer
from answering.facts import canonical
from retrieval.search import Hit

from .config import ApiSettings

log = logging.getLogger("api")
UNAVAILABLE = "Asistan şu anda yanıt veremiyor. Lütfen biraz sonra yeniden deneyin."
BUSY = "Asistan şu anda çok yoğun. Lütfen birkaç dakika sonra yeniden deneyin."
# Öğrenciler soruya kimlik numarası, telefon veya e-posta yazabilir; bunlar modele ve önbelleğe gitmez.
PERSONAL_DATA = [
    (re.compile(r"\b[1-9]\d{10}\b"), "[kimlik no]"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[e-posta]"),
    (re.compile(r"(?<!\d)(?:\+?90[\s-]?)?0?5\d{2}[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?!\d)"), "[telefon]"),
]


def mask_personal_data(text: str) -> str:
    for pattern, placeholder in PERSONAL_DATA:
        text = pattern.sub(placeholder, text)
    return text


def probe_dependencies(settings: ApiSettings) -> dict[str, bool]:
    """Gömme modeli (Ollama) ve Qdrant sunucusu yanıt veriyor mu? Yerel klasör modunda Qdrant hep hazırdır."""
    checks = {"ollama": f"{settings.ollama_url.rstrip('/')}/api/version"}
    if settings.qdrant_url:
        checks["qdrant"] = f"{settings.qdrant_url.rstrip('/')}/readyz"
    result = {}
    for name, url in checks.items():
        try:
            result[name] = httpx.get(url, timeout=3).is_success
        except httpx.HTTPError:
            result[name] = False
    return result


class Engine(Protocol):
    documents: int
    model_name: str

    def search(self, question: str) -> list[Hit]: ...
    def answer_from(self, question: str, hits: list[Hit]) -> Answer: ...
    def close(self) -> None: ...


class Worker:
    """Tek iş parçacığı: ekran kartı aynı anda tek soruyla uğraşır, SQLite bağlantıları yerinde kalır."""

    def __init__(self, factory: Callable[[], Engine]):
        self._factory = factory
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="asistan")
        self.engine: Engine | None = None
        self.in_progress = 0

    async def run(self, function, *args):
        return await asyncio.get_running_loop().run_in_executor(self._pool, function, *args)

    async def start(self) -> None:
        self.engine = await self.run(self._factory)

    async def stop(self) -> None:
        if self.engine:
            await self.run(self.engine.close)
        self._pool.shutdown(wait=False, cancel_futures=True)


class RateLimiter:
    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic):
        self._limit = per_minute
        self._clock = clock
        self._seen: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, client: str) -> bool:
        now, seen = self._clock(), self._seen[client]
        while seen and now - seen[0] >= 60:
            seen.popleft()
        if len(seen) >= self._limit:
            return False
        seen.append(now)
        return True


class AnswerCache:
    """Aynı soru (büyük-küçük harf, boşluk ve noktalama farkı gözetmeden) yeniden modele gitmez."""

    def __init__(self, size: int):
        self._size = size
        self._items: OrderedDict[str, Answer] = OrderedDict()

    @staticmethod
    def key(question: str) -> str:
        return " ".join(re.findall(r"[\w%]+", canonical(question)))

    def get(self, question: str) -> Answer | None:
        key = self.key(question)
        if key in self._items:
            self._items.move_to_end(key)
        return self._items.get(key)

    def put(self, question: str, answer: Answer) -> None:
        self._items[self.key(question)] = answer
        self._items.move_to_end(self.key(question))
        while len(self._items) > self._size:
            self._items.popitem(last=False)


class AskRequest(BaseModel):
    question: str


def present(answer: Answer) -> dict:
    """Kullanıcıya gidecek alanlar; ret nedeni yalnızca günlükte kalır."""
    return {
        "text": answer.text,
        "refused": answer.refused,
        # Çelişen hükümler yan yana gösterildi; arayüz bunu uyarı olarak biçimlendirir.
        "conflict": answer.reason == "celiski",
        "citations": [asdict(citation) for citation in answer.citations],
    }


def create_app(
    settings: ApiSettings,
    factory: Callable[[], Engine] | None = None,
    probe: Callable[[ApiSettings], dict[str, bool]] = probe_dependencies,
) -> FastAPI:
    if factory is None:
        from answering.runtime import Runtime

        factory = lambda: Runtime(settings)  # noqa: E731
    worker = Worker(factory)
    limiter = RateLimiter(settings.rate_limit_per_minute)
    cache = AnswerCache(settings.answer_cache_size)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await worker.start()
        yield
        await worker.stop()

    app = FastAPI(
        title="Fırat Üniversitesi Mevzuat Asistanı", lifespan=lifespan, docs_url=None, redoc_url=None
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/api/health")
    async def health(response: Response) -> dict:
        engine = worker.engine
        dependencies = await asyncio.to_thread(probe, settings)
        healthy = all(dependencies.values()) and engine.documents > 0
        if not healthy:
            response.status_code = 503
        return {
            "status": "ok" if healthy else "unavailable",
            "documents": engine.documents,
            "model": engine.model_name,
            "dependencies": dependencies,
            "waiting": worker.in_progress,
        }

    async def checked_question(body: AskRequest, request: Request) -> str:
        """Akış başlamadan çalışır; hatalar olay olarak değil HTTP durum koduyla döner."""
        question = mask_personal_data(" ".join(body.question.split()))
        if not 3 <= len(question) <= settings.max_question_length:
            raise HTTPException(
                422, f"Soru 3 ile {settings.max_question_length} karakter arasında olmalıdır."
            )
        if not limiter.allow(request.client.host if request.client else "?"):
            raise HTTPException(429, "Çok sık soru gönderdiniz. Lütfen bir dakika sonra yeniden deneyin.")
        if worker.in_progress >= settings.max_waiting:
            raise HTTPException(503, BUSY)
        return question

    @app.post("/api/ask", response_class=EventSourceResponse)
    async def ask(question: Annotated[str, Depends(checked_question)]) -> AsyncIterator[ServerSentEvent]:
        if cached := cache.get(question):
            yield ServerSentEvent(event="answer", data=present(cached))
            return
        if worker.in_progress:
            yield ServerSentEvent(event="status", data={"stage": "queued", "ahead": worker.in_progress})
        worker.in_progress += 1
        started = time.monotonic()
        try:
            yield ServerSentEvent(event="status", data={"stage": "searching"})
            hits = await worker.run(worker.engine.search, question)
            yield ServerSentEvent(event="status", data={"stage": "writing"})
            answer = await worker.run(worker.engine.answer_from, question, hits)
        except Exception:
            log.exception("yanıt üretilemedi")
            yield ServerSentEvent(event="error", data={"message": UNAVAILABLE})
            return
        finally:
            worker.in_progress -= 1
        # Soru metni günlüğe yazılmaz: öğrenciler kişisel bilgi yazabilir.
        log.info("yanıt: %s, %.1f sn", answer.reason or "kaynakli", time.monotonic() - started)
        cache.put(question, answer)
        yield ServerSentEvent(event="answer", data=present(answer))

    return app
