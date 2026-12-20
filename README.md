# Enterprise Support Agent

企业智能客服与工单管理系统的普通后端，包含用户认证、工单、附件上传、外部 HTTP 请求、异步任务和工程化能力。工单分析目前使用关键词规则，为后续接入 LLM、RAG 与 Agent 提供基础。

## 技术栈与架构

- Python 3.12、FastAPI、Uvicorn、Pydantic
- MySQL、SQLAlchemy ORM/连接池、PyMySQL、Alembic
- Redis、Celery、HTTPX、JWT、pwdlib/Argon2
- Docker Compose 与 pytest（内存 SQLite、模拟 Redis / HTTP）

```text
HTTP / Swagger
     |
 FastAPI (app/main.py)
     |-- routers + Pydantic + JWT/RBAC
     |-- SQLAlchemy -> MySQL (users / tickets / ticket_creation_records)
     |-- Redis DB 0: 缓存
     |-- Redis DB 3: 限流
     |-- Redis DB 4: 幂等请求协调；MySQL 持久化响应
     |-- HTTPX AsyncClient -> 外部 API
     |-- 本地/容器上传目录
     `-- Celery -> Redis DB 1 (Broker) -> Worker -> Redis DB 2 (Result Backend)

Alembic -> MySQL 迁移；Docker Compose 管理服务与持久化卷。
```

## 项目结构

```text
app/
  main.py                 应用入口、lifespan、健康检查与异常处理
  database.py             SQLAlchemy Engine、Session 与连接池
  models.py               数据库 ORM 模型
  schemas.py              Pydantic 请求和响应模型
  security.py             JWT、密码哈希和 RBAC 依赖
  http_client.py          共享 HTTPX 客户端
  redis_client.py         Redis 客户端配置
  celery_app.py           Celery Broker、Backend 与 Worker 配置
  routers/                用户、工单、外部 API、上传、后台任务、SSE
  services/               缓存、限流、幂等、文件、外部 HTTP 服务
  tasks/                  工单关键词分析任务
migrations/               Alembic 迁移脚本
tests/                    自动化测试
requirements.txt         Python 依赖
Dockerfile               应用镜像
compose.yaml              MySQL、Redis、迁移、API 与 Worker
.env.example              本地配置模板
```

## 本地开发

准备 Python 3.12 与本地 MySQL/Redis（Redis 需支持 DB 0 到 4）。在项目根目录执行：

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

仅在没有 `.env` 时复制模板。填写本机数据库地址、数据库名、账号和密码，以及自己生成的随机 `SECRET_KEY`；MySQL 中需先建立空的目标数据库。`DB_POOL_SIZE` 默认为 5，`DB_MAX_OVERFLOW` 为 5，`DB_POOL_TIMEOUT` 为 15 秒，`DB_POOL_RECYCLE` 为 1800 秒；可通过环境变量覆盖。Redis 默认连接 `127.0.0.1:6379`。本地开发需运行监听本机端口的 Redis 实例，Compose 全容器方式的 Redis 仅在容器网络内可达。

```powershell
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

另一个终端启动 Worker（Windows 开发环境使用 solo）：

```powershell
python -m celery -A app.celery_app:celery worker --loglevel=info --pool=solo
```

也可用 PyCharm 的 Compound 配置同时启动两个独立进程。已有数据库需先执行 `alembic upgrade head`。

## Docker Compose 部署

1. 安装并启动 Docker Desktop，准备 `.env`（至少有自己的 JWT `SECRET_KEY`）。
2. 创建 `.env.docker`，以下都是示例占位值，请自行填写密码：

```dotenv
MYSQL_DATABASE=enterprise_support_agent
MYSQL_USER=support_app
MYSQL_PASSWORD=replace_with_your_database_password
MYSQL_ROOT_PASSWORD=replace_with_your_root_password
```

3. 创建 `.env.docker.app`（容器内通过服务名 `redis` 访问 Redis）：

```dotenv
REDIS_CACHE_URL=redis://redis:6379/0
CELERY_BROKER_URL=redis://redis:6379/1
CELERY_RESULT_BACKEND=redis://redis:6379/2
RATE_LIMIT_REDIS_URL=redis://redis:6379/3
IDEMPOTENCY_REDIS_URL=redis://redis:6379/4
```

Compose 为 API、Worker 和 migrate 注入相同的 `DB_*` 配置，MySQL 用户、密码、数据库来自 `.env.docker`。实际环境文件由 Git 忽略。

```powershell
docker compose --env-file .env.docker config --quiet
docker compose --env-file .env.docker up -d --build
docker compose --env-file .env.docker ps -a
docker compose --env-file .env.docker logs migrate
docker compose --env-file .env.docker exec redis redis-cli ping
```

MySQL/Redis 健康后，migrate 自动执行 `alembic upgrade head`；成功退出（`Exited (0)`）后启动 API 与 Worker。MySQL、Redis 和 uploads 使用独立命名卷；API 仅绑定本机 `127.0.0.1:8000`。停止服务可使用 `docker compose --env-file .env.docker stop`。已初始化的 MySQL 数据卷应继续使用原密码，修改环境文件不会自动修改数据库账号密码。

## API 文档与功能

- Swagger: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- 健康检查: `/health`；数据库检查: `/db-health`

注册并登录取得 JWT 后，在 Swagger 的 **Authorize** 中填写 Token。受保护接口由后端验证 Bearer Token。主要接口：

| 方法 | 路径 | 功能 |
| --- | --- | --- |
| POST | `/users/register` | 注册普通用户 |
| POST | `/users/login` | 登录并生成 JWT |
| GET | `/users/me` | 当前账号 |
| GET | `/users/` | 管理员查看用户 |
| PATCH | `/users/{user_id}/role` | 管理员修改角色 |
| POST | `/tickets/` | 创建工单，必填 `Idempotency-Key` |
| GET | `/tickets` | 状态筛选、分页、按 ID 排序 |
| GET | `/tickets/{ticket_id}` | 工单详情 |
| PATCH | `/tickets/{ticket_id}` | 修改工单 |
| PATCH | `/tickets/{ticket_id}/close` | 关闭工单 |
| DELETE | `/tickets/{ticket_id}` | 删除工单 |
| POST | `/files/upload` | 登录用户上传 PDF/PNG/JPEG/TXT，最多 10 MB |
| GET | `/external/posts/{post_id}` | 外部 API 请求 |
| POST | `/background-tasks/tickets/{ticket_id}/analyze` | 提交分析任务，返回 task_id |
| GET | `/stream/demo` | SSE 进度演示 |

普通用户只能访问自己的工单，`agent` 和 `admin` 可以访问与操作全部工单；只有 `admin` 可以管理角色。首次管理员由授权数据库管理员将指定的已注册账号更新为 `admin`，之后使用角色接口管理。禁止管理员降低自己的角色。

列表缓存按用户/客服范围、版本和分页条件隔离；详情缓存按访问者、角色、工单和版本隔离，使用默认 60 秒 TTL。工单写入后更新相关缓存版本；缓存不可用时回源 MySQL。详情接口返回 `X-Cache`，并使用 Redis DB 3 实施每用户 30 次/60 秒限流，超过返回 429，Redis 不可用时按现有策略放行并记录日志。

工单创建的 `Idempotency-Key` 长度为 8–128。相同用户、相同请求与相同 Key 重放原响应，不同请求内容返回 409。DB 4 协调并发，MySQL 在工单事务内持久化响应，默认完成记录有效期 86400 秒。

## 后台任务

Worker 通过 Redis DB 1 消费工单分析任务，将关键词分析结果放入 DB 2（默认保留 3600 秒）。当前可由可信的服务端代码使用 `celery.AsyncResult(task_id).get(timeout=10)` 获取结果。SSE `/stream/demo` 演示事件格式与断开处理，尚未接入真实 Celery 进度。附件上传暂未关联具体工单。后续 AI 阶段将继续完善这些业务链路。

## 自动化测试

```powershell
python -m pytest -v
```

测试在收集阶段设置独立环境变量，数据库用内存 SQLite，Redis 客户端与外部 HTTP 请求使用模拟，上传文件写入 pytest 临时目录。不会连接开发/生产数据库，也不依赖实际 Worker。Docker 验收可另行验证 MySQL 迁移、Redis PING、API health 和 Celery `inspect ping`。