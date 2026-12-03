FROM node:22-bookworm-slim AS frontend

WORKDIR /build/frontend
ENV NEXT_TELEMETRY_DISABLED=1 \
    ARTWORKIQ_STANDALONE=1 \
    ARTWORKIQ_BACKEND_URL=http://127.0.0.1:8000
COPY frontend/package.json frontend/package-lock.json ./
COPY frontend/scripts/prepare-pdf.mjs ./scripts/
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NEXT_TELEMETRY_DISABLED=1 \
    ARTWORKIQ_BACKEND_URL=http://127.0.0.1:8000 \
    ARTWORKIQ_DATA=/data \
    ARTWORKIQ_TESSDATA=/usr/share/tesseract-ocr/5/tessdata
WORKDIR /app

RUN sed -i 's|http://deb.debian.org/|https://deb.debian.org/|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update -o APT::Update::Error-Mode=any \
    && apt-get install -y --no-install-recommends gosu libgomp1 libstdc++6 tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 artworkiq \
    && useradd --system --uid 10001 --gid artworkiq --home-dir /app artworkiq

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=frontend /usr/local/bin/node /usr/local/bin/node
COPY --from=frontend --chown=artworkiq:artworkiq /build/frontend/.next/standalone ./frontend
COPY --from=frontend --chown=artworkiq:artworkiq /build/frontend/.next/static ./frontend/.next/static
COPY --from=frontend --chown=artworkiq:artworkiq /build/frontend/public ./frontend/public
COPY backend/ ./backend/
COPY demo/ ./demo/
COPY scripts/start-container.sh ./scripts/
RUN sed -i 's/\r$//' /app/scripts/start-container.sh

# Limit memory retained by native allocators during repeated proof checks.
ENV MALLOC_ARENA_MAX=2 \
    MALLOC_TRIM_THRESHOLD_=65536 \
    MALLOC_MMAP_THRESHOLD_=131072 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    OPENCV_FOR_THREADS_NUM=1

EXPOSE 3000
CMD ["bash", "/app/scripts/start-container.sh"]
