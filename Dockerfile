# BrandPulse: one image for the API + React dashboard (default) and the Streamlit workbench.
#   docker build -t brandpulse .
#   docker run -p 8000:8000 -e LLM_PROVIDER=gemini -e GEMINI_API_KEY=... brandpulse
#   docker run -p 8501:8501 -e PORT=8501 brandpulse sh scripts/start.sh workbench

# ---- 1. build the React dashboard
FROM node:20-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- 2. Python runtime
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/app LLM_PROVIDER=offline
RUN useradd --create-home --home-dir /app --uid 10001 app
WORKDIR /app
COPY --chown=app:app requirements-deploy.txt ./
RUN pip install -r requirements-deploy.txt
COPY --chown=app:app . .
COPY --from=web --chown=app:app /web/dist web/dist
USER app
# Validate the workbook and build data/processed/ now, and bake the embedding model + Chroma index
# into the image, so a cold start (free instances sleep when idle) downloads nothing.
RUN python -m pipeline.build_model && python -m llm.knowledge
EXPOSE 8000
CMD ["sh", "scripts/start.sh", "api"]
