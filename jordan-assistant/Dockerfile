FROM python:3.12-slim AS base

WORKDIR /app

# Non-root user
RUN addgroup --system jordan && adduser --system --ingroup jordan jordan

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY scripts/ ./scripts/

USER jordan

# API process (default)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
