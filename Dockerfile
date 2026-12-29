# Hosted demo: one container serving the API and the built frontend, preloaded with synthetic data.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.lock backend/requirements.lock
RUN pip install --no-cache-dir -r backend/requirements.lock
COPY backend/ backend/
COPY data/reference/ data/reference/
COPY --from=web /web/dist frontend/dist
ENV PYTHONPATH=/app/backend PYTHONUNBUFFERED=1
RUN cd backend && python -m scripts.reset && python -m scripts.preload && chmod -R a+rwX /app/data
ENV LIFEGRAPH_PUBLIC_DEMO=1 LIFEGRAPH_STATIC_DIR=/app/frontend/dist
EXPOSE 80
CMD ["sh", "-c", "cd backend && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-80}"]
