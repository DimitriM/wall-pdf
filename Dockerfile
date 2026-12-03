# Versions are pinned so builds are reproducible; update them deliberately
ARG PYTHON_IMAGE=python:3.14.10-alpine3.24
ARG UV_VERSION=0.13.12


# Build stage: install the dependencies with uv
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv
FROM ${PYTHON_IMAGE} AS build

COPY --from=uv /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# fpdf2 requires fontTools, but the report only uses a small part of it: remove the rest
COPY main.py prune_fonttools.py ./
RUN /opt/venv/bin/python prune_fonttools.py


# Final stage: only Python, the installed dependencies and the scripts
FROM ${PYTHON_IMAGE}

LABEL org.opencontainers.image.title="wall-pdf" \
      org.opencontainers.image.description="Wallbox charging reports priced at the CREG home charging rate"

# Run as an unprivileged user instead of root
ARG APP_UID=10001
RUN addgroup -S -g ${APP_UID} app \
    && adduser -S -D -H -u ${APP_UID} -G app app \
    && mkdir /reports \
    && chown app:app /reports

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Europe/Brussels \
    WEB_HOST=0.0.0.0 \
    WEB_PORT=8888

# Code and dependencies are owned by root, so the app user can't modify them
COPY --from=build /opt/venv /opt/venv
COPY main.py web.py /app/

USER app

# main.py writes reports to the working directory; mount a volume here to keep them
WORKDIR /reports

# The web page listens on all addresses inside the container;
# publish it on localhost only, e.g. docker run -p 127.0.0.1:8888:8888 ...
EXPOSE 8888

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD wget -q -O /dev/null "http://127.0.0.1:${WEB_PORT}/" || exit 1

# Default: the web page. For a one-off PDF run: docker run ... wall-pdf python /app/main.py
CMD ["python", "/app/web.py"]
