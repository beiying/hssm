# G11 内测部署镜像：api 与 worker 共用（uvicorn / dramatiq 由 compose command 区分）。
# 构建上下文为仓库根目录（需 COPY frontend/）：
#   docker compose -f deploy/docker-compose.yml build

# ---- 前端构建（SPA 静态产物，由后端同端口托管，见 app/core/static.py）----
FROM node:20-alpine AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
# 国内构建加速（阿里云 ECS）；海外环境可删
RUN npm config set registry https://registry.npmmirror.com && npm ci
COPY frontend/ ./
RUN npm run build

# ---- 后端运行镜像 ----
FROM python:3.12-slim AS runtime
# 国内构建加速：apt 换腾讯云源（基础镜像为 Debian，源文件 debian.sources；
# mirrors.tencent.com 公网可达，对其他环境无害）
RUN sed -i 's|deb.debian.org|mirrors.tencent.com|g; s|security.debian.org|mirrors.tencent.com|g' /etc/apt/sources.list.d/debian.sources 2>/dev/null || true
# WeasyPrint(PDF) 系统库 pango/harfbuzz/fontconfig + 中文字体（PDF 中文渲染，
# macOS 开发机由系统字体覆盖、容器内必须显式安装，否则 PDF 中文为空白方块）；
# OpenCV 系统库（rapidocr 依赖非 headless cv2，slim 镜像缺 X/GL 库）
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libfontconfig1 \
        fonts-noto-cjk \
        libxcb1 libglib2.0-0 libgl1 libsm6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/*

# uv 经清华 pypi 安装（ghcr.io 国内不可达，pip 安装等效）
RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple uv

WORKDIR /app
# 固定 uid/gid = 1000：named volume 按数字属主挂载，useradd 不指定会随基础镜像的系统用户
# 编号漂移（10-30 构建 1000 → 11-15 构建 1002 → 12-04 构建 1000），重建后旧目录写不进去
# （2026-12-05 内测环境上传 500 实证，见 docs/deploy/staging-deploy.md 常见问题）
RUN groupadd --gid 1000 hssm \
    && useradd --uid 1000 --gid 1000 --create-home --shell /bin/false hssm

# 依赖层（lock 变化才重建）
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev

# 应用代码 + 迁移 + 前端产物
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./
COPY --from=frontend /build/dist ./dist

# 存储目录预先建好属主（named volume 首次挂载继承，避免容器内写权限问题）
RUN mkdir -p /app/var/storage && chown -R hssm:hssm /app/var

# RapidTable(SLANet-plus ~7.4MB) 构建期下载烧入镜像层——模型落包内 models 目录
# （site-packages/rapid_table/models，root 属主运行期只读），故须 root 身份预热；
# 运行时零模型外网依赖；构建机需可访问 ModelScope
RUN .venv/bin/python -c "from rapid_table import RapidTable; RapidTable()"

USER hssm

ENV STATIC_DIST_DIR=/app/dist \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE 8000
# api 默认命令；worker 由 compose 覆盖为 dramatiq
CMD [".venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
