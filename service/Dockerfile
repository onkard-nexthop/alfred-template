# --- web
FROM node:24-slim AS web
WORKDIR /web
COPY service/web/package.json service/web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY service/web/ ./
RUN npm run build
# --- runtime
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
# git, read-only: /history runs `git log` for the commit list.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*
ARG PORT
ENV PORT=${PORT} PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp UV_NO_CACHE=1 PYTHONPATH=/srv
WORKDIR /srv
COPY service/pyproject.toml service/uv.lock ./
RUN uv sync --frozen --no-dev
COPY alfred /srv/alfred
COPY service/app ./app
COPY --from=web /web/dist ./static
USER 1000:1000
EXPOSE ${PORT}
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import os,urllib.request; urllib.request.urlopen('http://localhost:%s/healthz' % os.environ['PORT'], timeout=3)"]
CMD ["sh", "-c", "exec /srv/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port $PORT --no-access-log"]
