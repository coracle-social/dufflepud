# Python 3.13.12+ hangs asyncio I/O under gevent's monkey patching, and coincurve
# has no wheels past 3.13, so 3.12 is the newest runtime that works.
FROM ghcr.io/astral-sh/uv:python3.12-trixie-slim

# Redis runs in the same container as the app; see ./entrypoint.
RUN apt-get update \
    && apt-get install -y --no-install-recommends redis-server \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# Install dependencies in their own layer so they're cached across code changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

COPY . .

ENV PATH="/app/.venv/bin:$PATH" \
    REDIS_URL=redis://127.0.0.1:6379

# Redis persists the kv store here; mount a volume to keep it across containers.
VOLUME /data

CMD ["./entrypoint"]
