FROM node:20-bookworm-slim AS frontend

WORKDIR /src
COPY data-agent-frontend/package.json data-agent-frontend/package-lock.json ./
RUN npm ci
COPY data-agent-frontend/ ./
ARG VITE_BASE=/
ARG VITE_API_BASE_URL=/api/v1
ARG VITE_USE_LOCAL_MENU=true
ENV VITE_BASE=$VITE_BASE \
    VITE_API_BASE_URL=$VITE_API_BASE_URL \
    VITE_USE_LOCAL_MENU=$VITE_USE_LOCAL_MENU
RUN npm run build


FROM python:3.11-slim

WORKDIR /app

ENV TZ=Asia/Shanghai \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    tzdata \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime \
    && echo $TZ > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

COPY data-agent-backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY data-agent-backend/ .
COPY --from=frontend /src/dist ./static

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
