# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV UV_LINK_MODE=copy
ENV UV_COMPILE_BYTECODE=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /workspace

COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/pyproject.toml
COPY apps/worker/pyproject.toml apps/worker/pyproject.toml
COPY packages packages
COPY apps/api apps/api

RUN apt-get update \
  && apt-get install -y --no-install-recommends ocrmypdf tesseract-ocr ghostscript qpdf \
  && rm -rf /var/lib/apt/lists/*

RUN uv sync --frozen --no-dev --package data-genie-api

WORKDIR /workspace/apps/api

ENV PATH="/workspace/.venv/bin:${PATH}"
ENV PORT=8080

EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
