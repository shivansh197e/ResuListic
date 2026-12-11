# ═══════════════════════════════════════════════════════════════
# ResuListic — Full-Stack AI & OCR Dockerfile
# Includes: Python 3.12, Tesseract OCR, Poppler Utils, spaCy NLP
# ═══════════════════════════════════════════════════════════════
FROM python:3.12-slim

# Prevent Python from writing .pyc files and buffer stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TESSERACT_CMD=/usr/bin/tesseract

# 1. Install system-level dependencies:
#    - tesseract-ocr & tesseract-ocr-eng: OCR engine for .png/.jpg/.jpeg resumes
#    - poppler-utils: PDF-to-image converter (pdftoppm/pdfinfo) for scanned PDFs
#    - libgl1 & libglib2.0-0: Required by OpenCV / imaging libraries
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    poppler-utils \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 2. Install Python dependencies first (cached Docker layer)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt && \
    python -m spacy download en_core_web_md

# 3. Copy application code (including static/ zero-build Vanilla JS SPA)
COPY . .

# Create temporary upload directory and run as non-root appuser
RUN mkdir -p /app/temp_uploads && \
    groupadd -r appuser && \
    useradd -r -g appuser -m -d /home/appuser appuser && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/api/health', timeout=3)" || exit 1

# 4. Launch FastAPI server behind reverse-proxy headers (uses $PORT or defaults to 8000)
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]

