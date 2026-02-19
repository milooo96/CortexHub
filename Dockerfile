FROM python:3.11-slim AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    # Required for PyMuPDF (PDF processing)
    libmupdf-dev \
    mupdf-tools \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -e .

# Runtime stage
FROM python:3.11-slim AS runtime

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    wget \
    gosu \
    # Tesseract OCR engine and multilingual packs
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-deu \
    tesseract-ocr-fra \
    tesseract-ocr-spa \
    tesseract-ocr-ita \
    tesseract-ocr-por \
    tesseract-ocr-nld \
    tesseract-ocr-pol \
    tesseract-ocr-tur \
    tesseract-ocr-rus \
    tesseract-ocr-ukr \
    tesseract-ocr-ara \
    tesseract-ocr-jpn \
    tesseract-ocr-kor \
    tesseract-ocr-chi-sim \
    tesseract-ocr-chi-tra \
    # libmupdf for PyMuPDF PDF rendering
    libmupdf-dev \
    mupdf-tools \
    # libgl for Pillow image ops
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application code
COPY api/ ./api/
COPY workers/ ./workers/
COPY web/ ./web/
COPY ops/docker-entrypoint.sh ./ops/docker-entrypoint.sh
COPY alembic/ ./alembic/
COPY alembic.ini ./alembic.ini

# Create non-root user and required directories
RUN useradd -m -u 1000 cortex && \
    mkdir -p /app/.fastembed_cache /app/data/uploads && \
    chown -R cortex:cortex /app && \
    chmod +x /app/ops/docker-entrypoint.sh

USER root

EXPOSE 8000

ENTRYPOINT ["/app/ops/docker-entrypoint.sh"]
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
