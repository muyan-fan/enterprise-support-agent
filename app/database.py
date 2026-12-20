import os

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# 加载项目根目录下的 .env 文件
load_dotenv()

# 从环境变量读取数据库配置
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_NAME = os.getenv("DB_NAME")

# Docker uses DATABASE_URL; local development uses individual variables.
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    if not all([DB_USER, DB_PASSWORD, DB_NAME]):
        raise RuntimeError("Database configuration missing")
    DATABASE_URL = URL.create(
        "mysql+pymysql", username=DB_USER, password=DB_PASSWORD,
        host=DB_HOST, port=int(DB_PORT), database=DB_NAME,
        query={"charset": "utf8mb4"},
    ).render_as_string(hide_password=False)

engine = create_engine(
    DATABASE_URL,

    # 连接池中维持的常规连接数量
    pool_size=int(
        os.getenv("DB_POOL_SIZE", "5")
    ),

    # 允许临时增加的连接数量
    max_overflow=int(
        os.getenv("DB_MAX_OVERFLOW", "5")
    ),

    # 等待连接池分配连接的最长时间
    pool_timeout=int(
        os.getenv("DB_POOL_TIMEOUT", "15")
    ),

    # 连接使用超过指定秒数后，在下次取出时回收
    pool_recycle=int(
        os.getenv("DB_POOL_RECYCLE", "1800")
    ),

    # 取出连接前检查连接是否有效
    pool_pre_ping=True,

    # 优先复用最近使用的连接
    pool_use_lifo=True,

    # PyMySQL 驱动连接超时配置
    connect_args={
        "connect_timeout": int(
            os.getenv("DB_CONNECT_TIMEOUT", "5")
        ),
        "read_timeout": int(
            os.getenv("DB_READ_TIMEOUT", "30")
        ),
        "write_timeout": int(
            os.getenv("DB_WRITE_TIMEOUT", "15")
        ),
    },
)

# 创建数据库会话工厂
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


# 所有 ORM 模型都继承这个基类
class Base(DeclarativeBase):
    pass


def get_db():
    # 创建一个数据库会话
    db = SessionLocal()

    try:
        # 将数据库会话提供给 FastAPI 接口
        yield db

    except Exception:
        # 请求处理过程中出现异常，回滚未提交的数据库操作
        db.rollback()

        # 继续抛出异常，让 FastAPI 正常处理
        raise

    finally:
        # 无论请求成功还是失败，都关闭数据库会话
        db.close()