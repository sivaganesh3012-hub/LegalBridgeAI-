FROM python:3.11-slim
WORKDIR /app
ENV ENABLE_OCR=1 TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata ENABLE_TRANSLATION=1 ENABLE_DENSE=1 HF_HUB_OFFLINE=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr-eng libgomp1 && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir -r requirements.txt 'PyMuPDF>=1.26,<2' 'torch==2.6.0' 'transformers>=4.45,<5' 'sentence-transformers>=3,<6' sentencepiece accelerate safetensors
COPY backend backend
COPY frontend frontend
COPY data data
COPY samples samples
COPY models models
ENV LEGALBRIDGE_PRIVATE=/app/private
EXPOSE 8000
CMD ["sh","-c","uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
