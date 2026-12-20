
import os

from celery import Celery
from dotenv import load_dotenv


# 加载项目根目录中的 .env
load_dotenv()


# Redis 消息代理地址
BROKER_URL = os.getenv(
    "CELERY_BROKER_URL",
    "redis://127.0.0.1:6379/1",
)

# Redis 结果存储地址
RESULT_BACKEND = os.getenv(
    "CELERY_RESULT_BACKEND",
    "redis://127.0.0.1:6379/2",
)


# 创建 Celery 应用
celery = Celery(
    "enterprise_support_agent",
    broker=BROKER_URL,
    backend=RESULT_BACKEND,
    include=[
        "app.tasks.ticket_tasks",
    ],
)


# Celery 配置
celery.conf.update(

    # 任务序列化
    task_serializer="json",

    # 只允许 JSON
    accept_content=["json"],

    # 任务结果序列化
    result_serializer="json",

    # 记录任务开始状态
    task_track_started=True,

    # 任务结果保留 1 小时
    result_expires=3600,

    # 每个 Worker 子进程一次预取一个任务
    worker_prefetch_multiplier=1,

    # Redis Broker 连接超时
    broker_connection_timeout=5,

    # Worker 启动时允许重试连接 Broker
    broker_connection_retry_on_startup=True,

    # 任务软超时：300 秒
    task_soft_time_limit=300,

    # 任务硬超时：360 秒
    task_time_limit=360,
)