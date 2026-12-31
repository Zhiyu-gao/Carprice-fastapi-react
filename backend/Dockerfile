FROM python:3.14-slim
ENV UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple UV_HTTP_TIMEOUT=180 PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

# 安装 uv（项目必需）
RUN pip install uv -i https://pypi.tuna.tsinghua.edu.cn/simple

WORKDIR /app

# 先只复制依赖清单：后端源码/运行数据变化时复用已安装的 Python 依赖与浏览器，避免重复下载
COPY pyproject.toml uv.lock ./
RUN uv sync --no-install-project

# 国内网络下 apt 官方源很慢，改用阿里云镜像；libgomp1 是 lightgbm / xgboost 运行所需
RUN for f in /etc/apt/sources.list /etc/apt/sources.list.d/debian.sources; do \
      [ -f "$f" ] && sed -i 's|deb.debian.org|mirrors.tuna.tsinghua.edu.cn|g' "$f"; \
    done && \
    apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

# 安装 Playwright 浏览器与系统依赖（用于爬虫）；与业务源码分层缓存
ENV PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.npmmirror.com/binaries/playwright
RUN uv run playwright install --with-deps chromium

COPY . /app

EXPOSE 8000

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
