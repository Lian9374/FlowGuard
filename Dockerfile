FROM node:22-bookworm-slim AS frontend
WORKDIR /web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
WORKDIR /app
COPY requirements.lock.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.lock.txt
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && python -m playwright install --with-deps chromium --only-shell && rm -rf /var/lib/apt/lists/*
COPY flowguard/ ./flowguard/
COPY README.md LICENSE ./
RUN pip install --no-deps .
COPY --from=frontend /web/dist ./web/dist
COPY deploy/ ./deploy/
CMD ["python", "-m", "uvicorn", "flowguard.console_api:app", "--host", "0.0.0.0", "--port", "8000"]
