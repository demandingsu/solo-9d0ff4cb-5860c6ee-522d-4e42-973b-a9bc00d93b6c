FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/data
VOLUME ["/app/data"]

EXPOSE 8000

# 关掉 .pyc 缓存与缓冲，容器内读环境变量决定数据库路径
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TYPESET_DB=/app/data/typeset.db

CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "run:app"]
