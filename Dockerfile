# Container image for the public SuperQode A2A endpoint.
#
# Built for Cloud Run, which sets PORT at runtime and requires the process to
# bind 0.0.0.0. Dependencies are installed from the locked uv.lock [a2a] extra
# so the deployed image runs the exact same dependency versions tested in CI.
#
# This lives at the repository root because Cloud Build uses the Dockerfile's
# directory as the build context, and the COPY steps below need the repository
# root as that context.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SUPERQODE_TELEMETRY=false \
    SUPERQODE_NO_SPLASH=1

WORKDIR /app

# uv resolves and installs considerably faster than pip, which matters because
# Cloud Run rebuilds the image on every source deploy.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# SuperQode uses a src layout, so the package is copied under src/ and the
# agent catalogue TOMLs and SuperGauge schema travel with it as package-data.
COPY pyproject.toml uv.lock README.md LICENSE NOTICE MANIFEST.in ./
COPY src ./src

RUN uv export --frozen --no-dev --extra a2a --no-emit-project -o /tmp/requirements-a2a.txt \
    && uv pip install --system --no-cache --require-hashes -r /tmp/requirements-a2a.txt \
    && uv pip install --system --no-cache --no-deps . \
    && rm -f /tmp/requirements-a2a.txt

# The advertised interface URLs. Cloud Run cannot know the custom domains mapped
# in front of it, and cards/discovery documents that advertise the run.app
# hostname would pin callers to an address you cannot move.
ENV SUPERQODE_A2A_PUBLIC_URL=https://a2a.superqode.dev \
    SUPERQODE_MCP_PUBLIC_URL=https://mcp.superqode.dev \
    SUPERQODE_ACP_PUBLIC_URL=https://acp.superqode.dev \
    SUPERQODE_A2A_UNDERSTAND_REQUESTS=0 \
    SUPERQODE_A2A_MAX_REQUEST_BYTES=262144

# Cloud Run injects PORT. The default keeps `docker run` working locally.
ENV PORT=8080
EXPOSE 8080

# --allow-remote is required because the server refuses a non-loopback bind
# without it. The harness skill stays off: on a remote bind SuperQode serves
# only the stateless public skills (factory-blueprint, factory-validate,
# supergauge-audit, and harness-shortlist), which need no repository, no shell,
# and no model call.
#
# SUPERQODE_A2A_UNDERSTAND_REQUESTS=0 guarantees zero model spend even for keyed
# shortlist calls. --no-task-store uses the bounded in-memory LRU/TTL task store
# (single-turn, per-process trial behavior). --supergauge-extension advertises
# the independent record audit/exchange profile on A2A 1.0.
CMD exec superqode serve a2a \
    --host 0.0.0.0 \
    --port ${PORT} \
    --public-url ${SUPERQODE_A2A_PUBLIC_URL} \
    --allow-remote \
    --supergauge-extension \
    --no-task-store
