# 使用 Python 3.12 作为基础镜像
FROM python:3.12-slim

# 设置 Python 运行环境
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# 设置工作目录
WORKDIR /app

# 复制依赖文件
COPY requirements.txt .

# 安装 Python 依赖
RUN python -m pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# 创建运行用户
RUN groupadd --system app \
    && useradd --system --gid app app \
    && mkdir -p /app/uploads

# 复制项目代码
COPY --chown=app:app . .

# 确保上传目录可写
RUN chown -R app:app /app/uploads

# 使用非 root 用户运行
USER app

# 暴露 FastAPI 端口
EXPOSE 8000

# 默认启动 FastAPI
# 默认启动 FastAPI
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]