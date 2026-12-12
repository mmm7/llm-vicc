# The rating site. Code only: the catalog, config, friends and ratings live in the mounted /data.
FROM python:3.12-slim

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH" JOKES_DATA_DIR=/data JOKES_CONFIG=/data/config.toml
RUN pip install --no-cache-dir uv

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"
# Activate friends.json (also revokes removed links), then serve.
CMD ["sh", "-c", "jokes friends sync && exec jokes serve --host 0.0.0.0 --port 8000"]
