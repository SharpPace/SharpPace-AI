# Platform planner image. Referenced by docker-compose.yml (platform-planner; profile: app).
#
# Build context is the REPOSITORY ROOT so the shared contracts package can be copied:
#   docker build -f agents/platform-planner/Dockerfile .
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/agents/platform-planner

WORKDIR /app/agents/platform-planner

# requirements/base.txt installs ../../packages/agent-contracts, resolved from WORKDIR.
COPY packages/agent-contracts /app/packages/agent-contracts
COPY agents/platform-planner/requirements/ requirements/
RUN pip install -r requirements/base.txt

COPY agents/platform-planner/src/ src/

RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8002

# Factory invocation avoids import-time Settings() construction. The planner is
# stateless: it holds no database or broker credentials.
CMD ["uvicorn", "src.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8002"]
