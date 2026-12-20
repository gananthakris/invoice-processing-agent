# --- 1. Build the React app ---------------------------------------------------
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npx tsc -b && npx vite build --outDir /web/dist

# --- 2. Python service --------------------------------------------------------
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY data/erp_seed.json ./data/erp_seed.json
COPY samples ./samples
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist ./src/invoice_agent/web

RUN useradd --create-home app && mkdir -p /app/var && chown app /app/var
USER app
ENV PATH="/app/.venv/bin:$PATH" INVOICE_DB=/app/var/invoices.db PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz')"
CMD ["sh", "-c", "invoice-agent serve --host 0.0.0.0 --port ${PORT}"]
