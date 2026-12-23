FROM python:3.11-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN useradd --create-home --uid 10001 app

FROM base AS api
# OpenCV, used by the text recognition library, needs these.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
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
VOLUME /app/data
EXPOSE 8000
HEALTHCHECK --start-period=30s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)"]
CMD ["python", "-m", "legalmind", "serve", "--host", "0.0.0.0"]

FROM base AS ui
COPY requirements-ui.txt .
RUN pip install --no-cache-dir -r requirements-ui.txt
COPY .streamlit ./.streamlit
COPY ui ./ui
USER app
EXPOSE 8501
HEALTHCHECK --start-period=20s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3)"]
CMD ["streamlit", "run", "ui/app.py", "--server.address", "0.0.0.0", "--server.headless", "true"]
