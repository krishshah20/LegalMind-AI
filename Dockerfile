FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN npm run build

FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN useradd --create-home --uid 10001 app
# OpenCV, used by the text recognition library, needs the first two. The last one reads answers
# aloud when the online voices have reached their limit.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 espeak-ng \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN mkdir -p data models && chown app data models
USER app
# The search models are part of the image, so no user waits for a download that may stall.
# Only the files this needs are copied first, so other code changes do not repeat it.
COPY legalmind/__init__.py legalmind/__main__.py legalmind/config.py ./legalmind/
COPY legalmind/retrieval/__init__.py legalmind/retrieval/local_models.py ./legalmind/retrieval/
ENV MODEL_DIR=/app/models
RUN for try in 1 2 3 4 5 6; do timeout 60 python -m legalmind download && exit 0; done; exit 1
ENV HF_HUB_OFFLINE=1
COPY legalmind ./legalmind
COPY --from=web /web/dist ./web/dist
VOLUME /app/data
EXPOSE 8000
HEALTHCHECK --start-period=30s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)"]
CMD ["python", "-m", "legalmind", "serve", "--host", "0.0.0.0"]
