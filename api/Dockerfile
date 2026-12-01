FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils nodejs npm \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY design_studio design_studio
COPY samples samples
COPY assets assets
COPY tools3d/package.json tools3d/package-lock.json tools3d/
RUN cd tools3d && npm ci --omit=dev
COPY tools3d/validate.js tools3d/previews.sh tools3d/
COPY api api

ENV PYTHONPATH=/app \
    REPO_ROOT=/app \
    DATA_DIR=/data \
    DS_AI_OFF=1

EXPOSE 8000
CMD ["uvicorn", "api.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
