# syntax=docker/dockerfile:1
#
# The pipeline's environment. docker-compose.yml mounts the checkout over /app, so the image
# supplies Python and the locked packages and the checkout supplies code, settings and results.
#
#   docker compose build pipeline   parsers, metadata, annotation, exporters
#   docker compose build ner        the same plus the entity model's runtime (ONNX Runtime)

FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv

# Extra dependency groups from pyproject.toml, e.g. "--group ner".
ARG UV_GROUPS=""

ENV PYTHONUTF8=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_CACHE_DIR=/var/cache/uv \
    PATH=/opt/venv/bin:$PATH \
    HOME=/tmp

WORKDIR /app

# Packages first, so a code change does not reinstall them.
COPY pyproject.toml uv.lock ./
COPY annotation/pyproject.toml annotation/pyproject.toml
RUN --mount=type=cache,target=/var/cache/uv \
    uv sync --frozen --no-install-package annotate $UV_GROUPS

COPY . .
RUN --mount=type=cache,target=/var/cache/uv \
    uv sync --frozen $UV_GROUPS \
 && install -m 755 docker/kol /usr/local/bin/kol \
 && sed -i 's/\r$//' /usr/local/bin/kol \
 && mkdir -p annotation/runs && chmod 777 annotation/runs

ENTRYPOINT ["kol"]
CMD ["help"]
