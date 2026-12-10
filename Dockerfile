# syntax=docker/dockerfile:1
# Based on LiveKit's uv template, adapted to this repo's src/ package layout.
ARG PYTHON_VERSION=3.13
FROM ghcr.io/astral-sh/uv:python${PYTHON_VERSION}-bookworm-slim AS base

# Print logs straight away, and precompile bytecode to shorten cold starts.
ENV PYTHONUNBUFFERED=1
ENV UV_COMPILE_BYTECODE=1

# --- Build stage: install dependencies with the compilers available ---
FROM base AS build

RUN apt-get update && apt-get install -y gcc g++ python3-dev \
  && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# Then the code, and install the project itself.
COPY . .
RUN uv sync --locked --no-dev

# --- Production stage: no compilers ---
FROM base

ARG UID=10001
RUN adduser --disabled-password --gecos "" --home "/app" --shell "/sbin/nologin" \
    --uid "${UID}" appuser

WORKDIR /app
COPY --from=build --chown=appuser:appuser /app /app
USER appuser

# Download the Silero VAD and turn detector model files into the image,
# so a call doesn't wait for them.
RUN uv run --no-sync python -m voice_ordering_agent.agent.agent download-files

# "start" connects to LiveKit Cloud and waits for calls.
CMD ["uv", "run", "--no-sync", "python", "-m", "voice_ordering_agent.agent.agent", "start"]
