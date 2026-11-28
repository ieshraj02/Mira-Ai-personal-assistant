# MIRA server: the API plus the built web app on one port.
#   docker compose up -d          (see docker-compose.yml)
# Free local voice (Piper + faster-whisper) is included by default. For a smaller image without
# it: docker compose build --build-arg MIRA_EXTRAS=

# ---- web app ---------------------------------------------------------------------------------
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- API -------------------------------------------------------------------------------------
FROM python:3.13-slim-bookworm AS api
RUN pip install --no-cache-dir uv==0.11.32
ARG MIRA_EXTRAS="local-voice"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project \
      $(for e in $MIRA_EXTRAS; do printf -- '--extra %s ' "$e"; done)
COPY backend/ ./
COPY --from=web /web/dist /app/web
COPY docker/entrypoint.sh /usr/local/bin/mira-entrypoint
RUN chmod +x /usr/local/bin/mira-entrypoint \
 && useradd --system --uid 10001 --home /data mira \
 && mkdir -p /data && chown mira /data

USER mira
ENV MIRA_ENVIRONMENT=production MIRA_WEB_DIR=/app/web MIRA_DATA_DIR=/data
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=4).status == 200 else 1)"
ENTRYPOINT ["mira-entrypoint"]
CMD ["uvicorn", "app.asgi:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
