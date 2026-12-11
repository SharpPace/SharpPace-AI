# Customer support agent image. Referenced by docker-compose.yml (customer-support-agent,
# customer-support-worker, customer-support-beat; profile: app).
#
# Build context is the REPOSITORY ROOT so the shared contracts package can be copied:
#   docker build -f agents/customer-support-agent/Dockerfile .
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/agents/customer-support-agent

WORKDIR /app/agents/customer-support-agent

# requirements/base.txt installs ../../packages/agent-contracts, resolved from WORKDIR.
COPY packages/agent-contracts /app/packages/agent-contracts
COPY agents/customer-support-agent/requirements/ requirements/
RUN pip install -r requirements/base.txt

COPY agents/customer-support-agent/src/ src/

RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8001

# Factory invocation avoids import-time Settings() construction.
CMD ["uvicorn", "src.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8001"]
