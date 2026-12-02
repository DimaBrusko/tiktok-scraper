FROM mcr.microsoft.com/playwright/python:v1.65.3-noble

RUN apt-get update \
    && apt-get install -y --no-install-recommends novnc websockify x11vnc \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv

ENV UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    DISPLAY=:99

WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
RUN uv sync --locked --no-dev

COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN mkdir -p /app/output /data/profile

EXPOSE 6080
ENTRYPOINT ["entrypoint.sh"]
