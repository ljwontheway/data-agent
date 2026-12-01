
# Data Agent Backend

Data Agent 的后端服务，基于 FastAPI 构建，负责智能对话、元数据管理、知识库检索、技能管理、数据导出和看板接口。

## 技术栈

- Python 3.11
- FastAPI
- LangGraph / LangChain
- SQLAlchemy / Alembic
- MySQL / ClickHouse / Redis
- ChromaDB / Milvus
- OpenTelemetry / Prometheus

## 主要能力

- 对话式数据分析与 SQL 生成
- 元数据管理：数据源、表、指标、业务术语、SQL 示例
- 知识库文档上传、切分、检索与问答
- 看板面板管理与刷新
- 技能注册、开关与热重载
- 数据导出

## 项目结构

```text
.
├── app/
│   ├── agent/          # Agent 编排与模型调用
│   ├── api/            # REST API 与中间件
│   ├── db/             # 数据库与缓存连接
│   ├── knowledge/      # 知识库处理
│   ├── metadata/       # 元数据模型与服务
│   ├── skills/         # 动态技能系统
│   └── tools/          # 业务工具集
├── alembic/            # 数据库迁移
├── deploy/             # Kubernetes / Kustomize 部署文件
├── skills/             # 内置技能定义
└── requirements.txt
```

## 环境要求

- Python 3.11+
- MySQL 8+
- Redis
- 至少一种分析数据源：ClickHouse 或华为云 DLI
- 至少一种向量存储：ChromaDB 或 Milvus
- 可用的 LLM / Embedding API Key

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置环境变量

只维护这一份配置。在仓库根目录把模板复制成 `.env`，本地启动和 Docker 都读它：

```bash
cp .env.example .env
```

重点配置项包括：

- `DEBUG`：仅控制开发调试体验，例如彩色控制台日志、异常回溯与诊断信息
- `LOG_TO_STDERR`：是否输出到标准输出/标准错误，Kubernetes/SLS 场景建议保持开启
- `LOG_TO_FILE`、`LOG_FILE_PATH`：是否额外写入文件，以及日志文件路径
- `MYSQL_HOST`、`MYSQL_PORT`、`MYSQL_USER`、`MYSQL_PASSWORD`、`MYSQL_DATABASE`
- `CLICKHOUSE_HOST`、`CLICKHOUSE_PORT`、`CLICKHOUSE_USER`、`CLICKHOUSE_PASSWORD`
- `REDIS_HOST`、`REDIS_PORT`、`REDIS_PASSWORD`
- `LLM_PROVIDER`、`LLM_API_KEY`
- `DASHSCOPE_API_KEY`、`QWEN_MODEL`、`QWEN_EMBEDDING_MODEL`
- `JWT_SECRET_KEY`
- `SQL_MAX_ROWS`、`SQL_TIMEOUT_SECONDS`、`SQL_MAX_MEMORY_BYTES`
- `SQL_MAX_CONCURRENT`、`SQL_QUEUE_TIMEOUT`、`SQL_CIRCUIT_BREAKER_MAX_ESTIMATED_MEMORY_BYTES`

说明：

- 如果配置值中包含 `#`、空格等特殊字符，建议使用引号包裹整个值。
- 生产环境请务必替换默认的 `JWT_SECRET_KEY`。
- `DEBUG` 不再隐式代表“是否写日志文件”，文件日志请通过 `LOG_TO_FILE` 单独控制。

与 ClickHouse 查询防护相关的推荐配置：

- `SQL_MAX_JOIN_COUNT`：允许的最大 JOIN 数，默认 `5`
- `SQL_MAX_SUBQUERY_DEPTH`：允许的最大子查询嵌套深度，默认 `3`
- `SQL_MAX_UNION_BRANCHES`：允许的最大 UNION 分支数，默认 `5`
- `SQL_ALLOW_CROSS_JOIN`：是否允许 CROSS JOIN，默认 `false`
- `SQL_REQUIRE_WHERE_CLAUSE`：复杂查询是否必须带过滤条件，默认 `true`
- `SQL_MAX_MEMORY_BYTES`：单条查询允许使用的最大内存，默认 `2000000000`
- `SQL_MAX_ROWS_TO_READ` / `SQL_MAX_BYTES_TO_READ`：单条查询允许扫描的数据上限
- `SQL_MAX_CONCURRENT` / `SQL_MAX_QUEUE_WAITERS` / `SQL_QUEUE_TIMEOUT`：查询并发、排队和等待超时控制
- `SQL_CIRCUIT_BREAKER_MAX_ESTIMATED_MEMORY_BYTES`：活跃查询的估算总内存上限，超过后拒绝新查询

### 3. 启动服务

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

启动后可访问：

- Swagger 文档：`http://localhost:8000/docs`
- 健康检查：`http://localhost:8000/health`
- 就绪检查：`http://localhost:8000/ready`
- 指标端点：`http://localhost:8000/metrics`

## Docker 一键部署

和本地使用同一份配置。仓库根目录执行：

```bash
cp .env.example .env
# 编辑 .env，至少填写 LLM_API_KEY
docker compose up -d --build
```

模板里的 MySQL 账号是 `root`，密码是 `dataagent`，库名是 `data_agent`。Redis 没有密码。Compose 只改连接地址：`MYSQL_HOST=mysql`，`REDIS_HOST=redis`。其余项，包括大模型和对象存储，都用这份 `.env`。文件已被 git 忽略。

浏览器打开 `http://localhost:8000`。页面和 `/api/v1` 都由同一个服务提供。

## API 前缀

默认 API 前缀为 `/api/v1`，前端通常通过以下路径访问：

- `/api/v1/chat/*`
- `/api/v1/metadata/*`
- `/api/v1/knowledge/*`
- `/api/v1/dashboard/*`
- `/api/v1/queries/*`
- `/api/v1/skills/*`
- `/api/v1/export/*`

WebSocket 路径：

- `/ws/chat/{session_id}`

## 部署

容器镜像由仓库根目录的 `Dockerfile` 构建，前后端打在同一个服务里。Kubernetes 配置：

- `deploy/base`
- `deploy/overlays/dev`
- `deploy/overlays/release`
- `deploy/overlays/prod`

## 查询防护与管理

后端已经为 LLM 生成 SQL 增加了多层 ClickHouse 防护：

- Prompt 层限制高风险查询模式，减少生成无过滤大查询的概率
- SQL 静态分析会拒绝过多 JOIN、过深子查询、CROSS JOIN、`SELECT * + JOIN` 等高风险语句
- 每条查询都会下推 ClickHouse 服务端 settings，包括执行超时、单查询内存、扫描上限、结果大小上限
- 运行时使用并发闸门和熔断保护，避免多条大查询叠加拖垮数据库
- 查询执行时会分配 `query_id`，支持通过管理接口查看活跃查询并手动取消

管理接口：

- `GET /api/v1/queries/active`：查看当前活跃查询
- `POST /api/v1/queries/{query_id}/cancel`：取消指定查询

建议同时在 ClickHouse 服务端为 Data Agent 专用账号配置独立 profile，作为最终兜底。

## 开发建议

- 新增数据表结构变更时，补充 Alembic 迁移。
- 新增技能时，可参考 `skills/` 与 `app/skills/` 下现有实现。
- 本地联调前请确认前端代理目标为 `http://localhost:8000`。


