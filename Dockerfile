FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    GOOGLE_GENAI_USE_VERTEXAI=TRUE \
    GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true \
    ENABLE_CLOUD_LOGGING=true \
    ENABLE_CLOUD_TRACE=true

WORKDIR /app

# Create a non-root user for least-privilege container execution.
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser

COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY nimbus_ops_agent ./nimbus_ops_agent
COPY evals ./evals

RUN chown -R appuser:appgroup /app
USER appuser

EXPOSE 8080

# Production runtime entrypoint using uvicorn over our ADK + FastAPI wrapper.
# Cloud Run binds $PORT; local development defaults to 127.0.0.1 via Makefile.
CMD ["sh", "-c", "uvicorn nimbus_ops_agent.runtime:fastapi_app --host 0.0.0.0 --port ${PORT:-8080}"]
