FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt 'PyMuPDF>=1.26,<2'
ENV ENABLE_OCR=1 ENABLE_DENSE=1 TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata
COPY backend backend
COPY frontend frontend
COPY data data
COPY samples samples
ENV LEGALBRIDGE_PRIVATE=/app/private
EXPOSE 8000
CMD ["sh","-c","uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
