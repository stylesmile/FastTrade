# syntax=docker/dockerfile:1

# ============================================================
# 阶段 1：构建前端（Vue 3 + Vite）
# ============================================================
FROM node:20-alpine AS frontend-builder

WORKDIR /build

# 先复制依赖清单，利用 Docker 层缓存
COPY front-web/package.json front-web/pnpm-lock.yaml ./
RUN corepack enable && corepack prepare pnpm@9.15.3 --activate && pnpm install --frozen-lockfile

COPY front-web/ ./
# VITE_APP_BASE_API=/api/v1 走同源相对路径，由后端托管 dist 并转发
RUN VITE_APP_BASE_API=/api/v1 VITE_API_BASE_URL= pnpm build

# ============================================================
# 阶段 2：后端运行环境
# ============================================================
FROM python:3.12-slim AS backend

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_DEV=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin appuser

COPY --from=astral-sh/uv:0.13.8 /uv /uvx /bin/

# 先复制依赖清单安装，再复制源码，提高缓存命中率
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-install-project --extra all-db

COPY backend/ ./

# 前端构建产物放到 backend/dist，由 FastTrade 启动时自动挂载到 /
COPY --from=frontend-builder /build/dist ./dist

RUN chown -R appuser:appuser /app
USER appuser

EXPOSE 8001

WORKDIR /app
ENTRYPOINT ["/bin/sh", "-c", "exec uv run --no-sync python main.py run --env=prod"]
