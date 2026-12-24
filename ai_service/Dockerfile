FROM python:3.13-slim
ENV UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple UV_HTTP_TIMEOUT=180 PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

RUN pip install uv -i https://pypi.tuna.tsinghua.edu.cn/simple

WORKDIR /app
COPY . /app

RUN uv sync

EXPOSE 8080

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
