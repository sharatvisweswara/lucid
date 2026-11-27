FROM python:3.13-slim-bookworm@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72 AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

# Use the hash-locked manylinux wheels, including cryptography. Bookworm cargo
# cannot build the locked cryptography source (Cargo.lock v4).
RUN pip install --no-cache-dir uv==0.13.8

WORKDIR /app

COPY pyproject.toml uv.lock alembic.ini ./
COPY .env.example ./
COPY migrations ./migrations
COPY scripts/docker ./scripts/docker
COPY src ./src

RUN uv sync --frozen --no-dev

FROM python:3.13-slim-bookworm@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

# OpenCV, pulled in by Docling's PDF pipeline, links against these runtime
# libraries even for headless document conversion.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libxcb1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv==0.13.8

WORKDIR /app

COPY --from=builder /app /app

ARG LUCID_REVISION=unknown
ARG LUCID_VERSION=dev
LABEL org.opencontainers.image.source="https://github.com/sharatvisweswara/lucid" \
      org.opencontainers.image.revision="${LUCID_REVISION}" \
      org.opencontainers.image.version="${LUCID_VERSION}"

EXPOSE 8000
