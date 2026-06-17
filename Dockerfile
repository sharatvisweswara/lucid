FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

RUN pip install --no-cache-dir uv

WORKDIR /app

COPY pyproject.toml uv.lock alembic.ini ./
COPY .env.example ./
COPY migrations ./migrations
COPY scripts/docker ./scripts/docker
COPY src ./src

RUN uv sync --frozen --no-dev

EXPOSE 8000
