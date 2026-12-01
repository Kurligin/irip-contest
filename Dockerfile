# Contest service: React build served by the FastAPI backend from one image.
# Layout mirrors the repo (/app/backend, /app/frontend/dist), so paths relative to the repo root work.

FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS backend
RUN pip install --no-cache-dir uv
WORKDIR /app/backend
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache

# Runtime has the same Python as the build stage, so the venv is copied as is; uv itself stays behind.
FROM python:3.12-slim
RUN useradd --system --uid 10001 app && mkdir /data && chown app /data
WORKDIR /app/backend
COPY --from=backend /app/backend/.venv .venv
COPY backend/app app
# Минцифры root CA for GigaChat only (GIGACHAT_CA_FILE), not added to the system store
COPY backend/certs certs
COPY --from=frontend /app/frontend/dist /app/frontend/dist
ENV PATH=/app/backend/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
