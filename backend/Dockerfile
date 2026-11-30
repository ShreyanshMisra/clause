# Keep in sync with CI (.github/workflows/ci.yml) and pyproject.toml.
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends --fix-missing \
    libpango-1.0-0 libpangocairo-1.0-0 libgdk-pixbuf-2.0-0 libffi-dev libcairo2 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
ENV VECTOR_BACKEND=local \
    ENV=production \
    PYTHONUNBUFFERED=1
EXPOSE 8000
# Bind immediately; heavy warmup (NER model, statute index) runs on a background thread.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
