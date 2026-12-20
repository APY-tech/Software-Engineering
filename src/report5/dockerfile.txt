# 课程平台离线提供的基础镜像（linux/amd64）
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/data \
    HOST=0.0.0.0 \
    PORT=8080

# 依赖清单与离线 wheel 先入镜像；本项目运行时只用标准库，清单仅含注释
COPY requirements.txt ./
COPY wheels/ /wheels/
RUN python -m pip install --no-cache-dir --no-index --find-links=/wheels -r requirements.txt

# 普通用户运行，业务数据写入挂载到 /data 的数据卷
RUN useradd --create-home appuser && mkdir -p /data && chown appuser:appuser /data

COPY app/ ./app/
USER appuser

EXPOSE 8080
CMD ["python", "-m", "app.main"]
