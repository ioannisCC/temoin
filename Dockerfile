# Témoin: one process. Railway sets PORT; the volume is mounted at /data.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.7.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 TEMOIN_DATA_DIR=/data
WORKDIR /app
COPY pyproject.toml uv.lock COMMIT* ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY web ./web
RUN uv sync --locked --no-dev && useradd --system --uid 10001 app && mkdir -p /data && chown app /data
USER app
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT','8080'),timeout=2)"
CMD ["sh", "-c", "exec /app/.venv/bin/uvicorn --factory temoin.main:app --host 0.0.0.0 --port ${PORT:-8080} --no-proxy-headers --no-access-log"]
