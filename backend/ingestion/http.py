import time

import httpx

from .config import Settings


class PoliteClient:
    """İstekleri sıraya koyan, geçici hatalarda yeniden deneyen HTTP istemcisi."""

    RETRY_STATUSES = {429, 500, 502, 503, 504}

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None, attempts: int = 4):
        self._delay = settings.request_delay_seconds
        self._backoff = settings.retry_backoff_seconds
        self._attempts = attempts
        self._last_request = 0.0
        self._client = httpx.Client(
            base_url=settings.source_base_url,
            timeout=settings.request_timeout_seconds,
            headers={"User-Agent": "mevzuat-indexer/0.1"},
            follow_redirects=True,
            transport=transport,
        )

    def get(self, url: str, **kwargs) -> httpx.Response:
        for attempt in range(1, self._attempts + 1):
            self._wait_turn()
            try:
                response = self._client.get(url, **kwargs)
            except httpx.TransportError:
                if attempt == self._attempts:
                    raise
            else:
                if response.status_code not in self.RETRY_STATUSES or attempt == self._attempts:
                    if response.status_code != httpx.codes.NOT_MODIFIED:
                        response.raise_for_status()
                    return response
            time.sleep(self._backoff * 2 ** (attempt - 1))
        raise AssertionError("unreachable")

    def _wait_turn(self) -> None:
        remaining = self._delay - (time.monotonic() - self._last_request)
        if remaining > 0:
            time.sleep(remaining)
        self._last_request = time.monotonic()

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *_exc) -> None:
        self._client.close()
