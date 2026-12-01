# Project Instructions

This file provides context for AI assistants working on this project.

## 项目概要

- **名称**: Data Agent Backend
- **类型**: Python 3.11 + FastAPI 后端服务
- **定位**: 基于 LLM 的智能对话式数据分析平台，支持 NL-to-SQL、RAG 知识库问答、动态技能系统
- **语言**: 简体中文（项目文档、代码注释、用户界面均为中文）

---

## 技术栈

| 层 | 技术 |
|---|---|
| 运行时 | Python 3.11, Uvicorn |
| Web 框架 | FastAPI, WebSocket |
| Agent 编排 | LangGraph >= 1.0.10, LangChain >= 1.2.0 |
| 元数据存储 | MySQL 8+ (SQLAlchemy 2.x + Alembic) |
| 查询引擎 | ClickHouse / 华为云 DLI |
| 向量存储 | ChromaDB / Milvus（通过 `VECTOR_STORE_TYPE` 切换） |
| 缓存 | Redis |
| 可观测性 | OpenTelemetry (Trace) + Prometheus (Metrics) |
| LLM 提供商 | DashScope / OpenAI / DeepSeek / Zhipu / Moonshot / OpenRouter / Custom |
| 授权 | JWT + SSO（可选） |

---

## 模块结构

```
app/
├── agent/            # LangGraph 图编排、LLM 工厂、Prompt 模板、查询解析器
│   ├── llm_providers/  # LLM 提供商适配（dashscope, openai, deepseek, zhipu, moonshot, openrouter, custom）
│   └── prompts/        # Prompt 模板（chart, division_detector, game_detector, query_parser, supervisor, text2sql, validation）
│   ├── graph.py          # 核心 LangGraph 工作流
│   ├── llm.py            # LLM 调用封装
│   ├── query_parser.py   # 查询解析
│   ├── sql_agent.py      # SQL 生成 Agent
│   ├── chart_agent.py    # 图表生成 Agent
│   ├── export_agent.py   # 数据导出 Agent
│   ├── validation_agent.py # SQL 校验 Agent
│   └── supervisor.py     # Supervisor Agent
├── api/              # REST API 与中间件
│   ├── routes/         # 路由: auth, chat, chat2, metadata, dashboard, export, knowledge, skills, queries
│   ├── middleware/      # 中间件: auth, permission, request_logging
│   └── websocket.py    # WebSocket 聊天处理器
├── auth/             # SSO 客户端、JWT 认证、数据脱敏、权限检查
├── config.py         # pydantic-settings 全局配置（从 .env 加载）
├── db/               # 数据库连接层: MySQL, ClickHouse, DLI, Redis, ChromaDB, Milvus, 向量存储抽象
├── knowledge/        # 文档分块服务与知识库检索
├── metadata/         # 元数据模型（数据源、表、指标、业务术语、SQL 示例）、向量同步
├── models/           # 业务模型: datart_user, query_intent
├── semantic/         # 语义层: compiler, metric_graph, resolver
├── services/         # 领域服务: user_config, query_cache
├── skills/           # 动态技能系统: base, executor, manifest, registry
├── tools/            # 业务工具: ClickHouse/DLI 查询封装、图表生成、查询防护、SQL 校验、sqlglot 权限分析
├── utils/            # 工具函数: timer
├── main.py           # 应用入口（生命周期、路由注册、中间件、全局异常处理）
├── logging_config.py # 日志配置
├── metrics.py        # Metrics 定义
└── tracing.py        # OpenTelemetry 链路追踪初始化

alembic/            # 数据库迁移脚本
deploy/             # Kubernetes 部署配置（base + overlays: dev, gray, pre, release, prod）
skills/             # 内置技能定义（YAML manifest + Python handler）
logs/               # 运行时日志输出
uuid_utils/         # UUID 兼容工具
```

---

## API 概览

所有 REST 路由前缀为 **`/api/v1`**：

| 路径 | 用途 |
|---|---|
| `/api/v1/auth/*` | 认证 |
| `/api/v1/chat/*` | 传统对话 |
| `/api/v1/chat2/*` | 双模式对话（analysis / knowledge）—— 前端主力端点 |
| `/api/v1/metadata/*` | 数据源 / 表 / 指标 / 术语管理 |
| `/api/v1/knowledge/*` | 知识库文档上传与检索 |
| `/api/v1/dashboard/*` | 看板面板管理 |
| `/api/v1/queries/*` | 活跃查询查看与取消 |
| `/api/v1/skills/*` | 技能 CRUD |
| `/api/v1/export/*` | 数据导出 |

WebSocket: `/ws/chat/{session_id}`  
健康检查: `/health`, `/ready`  
指标: `/metrics`

---

## 核心架构

### 双模式 Agent 编排（LangGraph）

核心是 `app/agent/graph.py` 中的状态化 LangGraph 工作流，通过 `chat_mode` 分流：

```
START → _route_by_chat_mode
  knowledge 模式: knowledge_qa → response → END
  analysis  模式: dispatch → metric_query / data_analysis / general_chat / skill_* → response → END
```

- 数据分析命中指标后，由 `app/semantic/compiler.py` 拼接 SQL；未命中则走 NL2SQL
- 技能系统通过 `SkillRegistry` 动态注入节点

### SQL 多层防护

1. **Prompt 层**: 限制高风险查询模式，减少无过滤大查询的概率
2. **静态分析** (sqlglot): 拒绝过多 JOIN、过深子查询、CROSS JOIN、`SELECT * + JOIN` 等
3. **ClickHouse 服务端 settings 下推**: 执行超时、单查询内存、扫描上限、结果大小上限
4. **运行时并发闸门 + 熔断保护**: 避免多条大查询叠加拖垮数据库
5. **query_id**: 每条查询分配唯一 ID，支持管理接口查看活跃查询并手动取消

---

## 关键命令

```bash
# 安装依赖
pip install -r requirements.txt

# 开发启动（热重载）
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 生产启动（4 workers）
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4

# 数据库迁移
alembic revision --autogenerate -m "description"
alembic upgrade head

# Docker 构建（仓库根目录，前后端同一个镜像）
docker build -t data-agent .
docker run --env-file .env -p 8000:8000 data-agent
```

**快速访问**:
- Swagger: `http://localhost:8000/docs`
- 健康检查: `http://localhost:8000/health`
- 就绪检查: `http://localhost:8000/ready`
- 指标: `http://localhost:8000/metrics`

---

## 环境配置

配置文件为仓库根目录的 `.env`（参考根目录 `.env.example`），通过 `app/config.py` 中的 pydantic-settings 加载。

**关键配置项**:

- `MYSQL_*` — 元数据 MySQL
- `DATART_MYSQL_*` — Datart 用户数据库（独立于元数据 MySQL）
- `CLICKHOUSE_*` / `DLI_*` — 分析查询引擎
- `MILVUS_*` — 向量数据库
- `REDIS_*` — 缓存
- `LLM_PROVIDER` / `LLM_API_KEY` — LLM 提供商与密钥
- `DASHSCOPE_API_KEY` / `QWEN_MODEL` / `QWEN_EMBEDDING_MODEL` — 兼容配置
- `SSO_ENABLED` / `JWT_SECRET_KEY` — 认证
- `SQL_MAX_*` / `SQL_TIMEOUT_*` — 查询防护参数
- `LLM_SQL_GENERATION_ENABLED` — 是否启用 LLM 直接 SQL 生成

**重要说明**:
- `DEBUG` 仅控制开发者友好的诊断信息（彩色日志、异常回溯），不决定文件日志开关
- 日志文件通过 `LOG_TO_FILE` 独立控制
- 生产环境请务必替换默认的 `JWT_SECRET_KEY`

---

## CI/CD 与部署

- **CI**: Jenkins (Jenkinsfile) — Docker 镜像构建 + 单元测试
- **CD**: Kubernetes 部署 via kustomize
- **覆写环境**: dev, gray, pre, release, prod
- **无需集成测试框架**: 项目根目录无正式测试套件，外部 CI 执行

---

## 代码规范

- PEP 8 缩进（4 空格），行宽 88 字符（推荐 Black 格式化）
- 导入分组：标准库 → 第三方 → 本地模块，组间空行分隔，禁止 `import *`
- 所有函数和类必须包含类型注解和 docstring
- 布尔变量/函数使用 `is_` / `has_` / `should_` 前缀
- 类不超过 2000 行，嵌套不超过 3 层
- 类名：`PascalCase`，常量：`UPPER_SNAKE_CASE`
- 禁止冗余注释（如 `i += 1  # 增加 i`）
- 使用描述性的中间变量（例如 `user_count = len(users)` 而不是直接使用 `len(users)` 三次）

---

## 行为准则

- 当有多种方法可供选择时，要多问问题。我们可以一起做出设计决策
- 切勿妄加猜测，不要掩盖困惑。要坦诚地列出各种权衡取舍
- 如有疑问，请随时提问。误导性信息比没有信息更糟糕
- 用最少的代码解决问题。不要任何推测性的代码
- 只碰你必须碰的东西。只清理你自己的烂摊子
- 定义成功标准。循环直至验证通过

---

## 重要说明

- 项目已有 `CLAUDE.md` 供 Claude Code 使用，`AGENTS.md` 面向通用 AI 助手，两者内容互补但不重复
- 前端项目独立维护，本仓库仅为后端服务
- `uuid_utils/compat/` 包含 UUID 兼容性工具
- 查询层面支持 SQL 模板 + 多轮对话复用
- 技能支持热重载，通过 `SkillRegistry.sync_with_db()` 从数据库同步
