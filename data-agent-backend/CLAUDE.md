# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Data Agent Backend — a FastAPI-based service for conversational data analysis. It uses LangGraph for agent orchestration, supports NL-to-SQL generation for ClickHouse/Huawei DLI, RAG-based knowledge retrieval, and a dynamic skill system.

## Tech Stack

- Python 3.11, FastAPI, Uvicorn
- LangGraph >= 1.0.10, LangChain >= 1.2.0
- SQLAlchemy 2.x + Alembic (MySQL metadata store)
- ClickHouse / Huawei Cloud DLI (query engines)
- ChromaDB / Milvus (vector stores)
- Redis (caching)
- OpenTelemetry + Prometheus (observability)

## Key Commands

### Development

```bash
# Install dependencies
pip install -r requirements.txt

# Run dev server (with hot reload)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Run with 4 workers (production-like)
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Docker

在仓库根目录构建，前后端打进同一个镜像：

```bash
docker build -t data-agent .
docker run --env-file .env -p 8000:8000 data-agent
```

### Database Migrations

```bash
# Generate a new migration (after model changes)
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head
```

### Endpoints

- Swagger: `http://localhost:8000/docs`
- Health: `http://localhost:8000/health`
- Readiness: `http://localhost:8000/ready`
- Metrics: `http://localhost:8000/metrics`
- WebSocket: `/ws/chat/{session_id}`

## Architecture

### Agent Orchestration (LangGraph)

The core is a stateful LangGraph workflow (`app/agent/graph.py`). The graph has been simplified to a **dual-mode architecture** driven by `chat_mode`:

```
START -> _route_by_chat_mode
  knowledge mode: knowledge_qa -> response -> END
  analysis mode:  template_match -> response -> END
```

- **Async graph**: `build_async_agent_graph()` / `async_run_agent()` (used by the API)
- `AgentState` (TypedDict, total=False) carries data between nodes

**Important**: Analysis mode goes through `metric_query`. Registered but unwired nodes such as `intent`, `query_parse`, and `sql_query` are not on the compiled graph.

Active skills are dynamically injected as nodes from `SkillRegistry` (edges go to `response`).

### Metric-First Data Analysis Flow

1. Match an active metric by name, Chinese name, alias, or vector similarity
2. The model extracts `group_by` and `filters` only
3. `app/semantic/compiler.py` builds SQL from the metric definition
4. Execute the SQL on the metric's data source
5. If no metric matches, fall back to NL2SQL

### Module Structure

| Module | Purpose |
|--------|---------|
| `app/agent/` | LangGraph nodes, LLM provider factory, prompts, query parser |
| `app/api/routes/` | REST endpoints: chat, chat2, metadata, dashboard, export, knowledge, skills, queries, auth |
| `app/api/websocket.py` | WebSocket chat handler |
| `app/db/` | Database connections: MySQL, ClickHouse, DLI, Redis, ChromaDB, Milvus, vector_store abstraction |
| `app/knowledge/` | Document chunking and knowledge service |
| `app/metadata/` | Metadata models (data sources, tables, glossary, SQL examples), vector sync |
| `app/skills/` | Dynamic skill system: base class, registry, executor, manifest |
| `app/tools/` | Business tools: ClickHouse/DLI query wrappers, chart generator, query guard, SQL safety, SQL permission |
| `app/semantic/` | Semantic layer: metric graph, resolver, template engine |
| `app/auth/` | SSO client, JWT auth, data masking, permission checks, PermissionContext |
| `app/services/` | Domain services: user_config, query_cache |
| `skills/` | External skill definitions (YAML manifests + Python handlers) |

### Key Design Points

- **LLM providers**: Pluggable via factory pattern (`app/agent/llm_providers/`). Supports DashScope, OpenAI, DeepSeek, Zhipu, Moonshot, OpenRouter, custom.
- **SQL safety**: Multi-layer protection — prompt-level, static analysis (sqlglot), runtime concurrency gate, circuit breaker, ClickHouse server-side settings pushdown. See `app/tools/query_guard.py` and `app/tools/clickhouse_tool.py`.
- **Vector stores**: Abstraction in `app/db/vector_store.py` — switch between ChromaDB and Milvus via `VECTOR_STORE_TYPE` env var.
- **Semantic layer**: `app/semantic/` resolves metric/dimension intents into SQL with JOIN graphs. SQL templates in metadata can shortcut full NL-to-SQL.
- **Config**: All in `app/config.py` via pydantic-settings, loaded from the repository root `.env`. See the root `.env.example` for all options. `DEBUG` only controls developer-friendly diagnostics (colorful logs, backtraces); it does NOT decide file logging.
- **No test suite** exists in the project root. Tests are run externally via CI (Jenkinsfile). Ad-hoc test scripts (`test_*.py`) may exist but are not part of a formal test framework.
- **CI/CD**: Jenkinsfile builds Docker image and deploys to Kubernetes via kustomize overlays (`deploy/base`, `deploy/overlays/{dev,release,prod}`). `test.Jenkinsfile` handles test environment deployments.

### API Prefix

All routes are under `/api/v1`. Key paths:
- `/api/v1/chat/*` — legacy conversations
- `/api/v1/chat2/*` — dual-mode chat (analysis / knowledge), primary frontend endpoint
- `/api/v1/metadata/*` — data source/table/glossary management
- `/api/v1/knowledge/*` — document upload/retrieval
- `/api/v1/dashboard/*` — dashboard panels
- `/api/v1/queries/*` — active query management (view/cancel)
- `/api/v1/skills/*` — skill CRUD
- `/api/v1/export/*` — data export

## Python Code Generation Guidelines

When generating Python code for me, you must strictly follow these rules. These rules take precedence over your default behavior.

### 1. Code Style (Explicit Rules)
- Strictly adhere to PEP 8. Use 4 spaces for indentation. Limit lines to a maximum of 88 characters (recommend using black formatting).
- Group imports as follows: standard library → third-party libraries → local modules. Leave one blank line between each group. Do not use `import *`.
- All functions and classes must have type annotations (including `-> None` if there is no return value).

### 2. Naming Conventions (Clarity First)
- Variables and functions: `snake_case`. Names should be self-explanatory. Avoid single letters (except loop variables like `i`, `j`).
- Class names: `PascalCase`. Constants: `UPPER_SNAKE_CASE`.
- Boolean variables/functions must use prefixes `is_`, `has_`, `should_` (e.g., `is_valid`, `has_permission`).

### 3. Comment Requirements (Clear and Necessary)
- **File header**: Provide a brief description of the module’s purpose (use a multi-line docstring).
- **Every function/class**: Must include a docstring describing its purpose, parameters, return value, and possible exceptions raised.
- **Complex logic**: Must include inline comments explaining *why* it is done that way, not *what* is being done.
- **Prohibited**: Redundant comments (e.g., `i += 1  # increment i`) and outdated comments.

### 4. Readability Enhancements
- Classes should not exceed 2000 lines; each class must have a single responsibility.
- Avoid deep nesting (if nesting exceeds 3 levels, refactor into smaller functions).
- Use descriptive intermediate variables (e.g., `user_count = len(users)` instead of using `len(users)` three times directly).

### 5. Code of Conduct
- When multiple approaches are available, ask questions. We can make design decisions together.
- Never guess, never cover up confusion. Be honest about trade-offs.
- When in doubt, ask. Misleading information is worse than no information.
- Solve the problem with minimal code. No speculative code.
- Touch only what you must. Clean only your own mess.
- Define success criteria. Loop until verified.