# API ve veri işleri (toplama, indeksleme, ölçüm) için ortak imaj.
# Derleme bağlamı proje köküdür: docker build -f backend/Dockerfile .
FROM ghcr.io/astral-sh/uv:0.13.17 AS uv

FROM python:3.12-slim
COPY --from=uv /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUTF8=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app/backend

# Bağımlılıklar kod değişince yeniden kurulmasın diye ayrı katmanda.
# "claude" ekstrası, .env'den Claude'a geçilebilsin diye kurulur.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --extra claude --no-install-project

COPY backend/ ./
COPY config/ /app/config/

# Kök dışı kullanıcı; /app/data birim olarak bağlanır ve bu kullanıcıya ait olmalıdır.
RUN useradd --uid 10001 --create-home asistan && mkdir -p /app/data && chown asistan /app/data
USER asistan

ENV API_HOST=0.0.0.0 \
    API_PORT=8000
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"

CMD ["python", "-m", "api"]
