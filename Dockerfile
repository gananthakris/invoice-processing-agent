FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY data/erp_seed.json ./data/erp_seed.json
COPY samples ./samples
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:$PATH" INVOICE_DB=/app/var/invoices.db
EXPOSE 8000
CMD ["invoice-agent", "serve", "--host", "0.0.0.0", "--port", "8000"]
