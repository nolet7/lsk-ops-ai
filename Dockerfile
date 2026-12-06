# One image, five Cloud Run services. The APP variable picks which one runs:
#   validator | forecast | assistant | governance | ui
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    LSK_MODEL_DIR=/app/models \
    LSK_DATA_DIR=/app/data \
    DATABASE_URL=sqlite:////tmp/lsk_ops.db \
    PORT=8080 \
    APP=assistant

WORKDIR /app

COPY requirements.txt requirements-ui.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-ui.txt "google-genai>=1.0"

COPY src ./src
COPY ui ./ui
COPY data ./data
COPY scripts ./scripts
COPY docker/entrypoint.sh /entrypoint.sh

# Train models at build time so every container starts with versioned artifacts.
# sed strips Windows CRLF line endings in case the repo was checked out on Windows.
RUN python -m lsk_ops.forecast.train > /dev/null \
    && sed -i 's/\r$//' /entrypoint.sh \
    && chmod +x /entrypoint.sh \
    && useradd --create-home --uid 10001 lsk \
    && chown -R lsk /app
USER lsk

EXPOSE 8080
ENTRYPOINT ["/bin/sh", "/entrypoint.sh"]
