# Data Agent

Data Agent 是一款企业级智能数据分析 Agent。让查数\问数像聊天一样直接。说出日期、游戏和想看的指标，就能拿到按统一口径算好的结果，不用自己写 SQL，也不用在多张报表之间来回核对。

适合两类人一起用。业务同学负责提问：查某一天的注册数，或把一段时间按日期拆开看趋势。数据同学负责把常用指标事先定义好，包括怎么计算、能按哪些条件筛选、时间以哪一列为准。之后同样的问题会走同一套口径，换一个人问，数字也对得上。

问到还没定义过的指标时，系统会根据已经接入的数据表继续查找，尽量给出可用的查询，而不是直接拒绝。查完的结果可以做成图表，钉到看板上反复查看，也可以导出。遇到概念或口径不清楚，还可以先在知识库里问；库里没有对应文档时，会用通用说明帮你回答。

## 能做什么

- **用说话的方式查数。** 例如「查昨天王者荣耀的用户注册数」，或「查最近一周，并按日期分组」。
- **口径事先定好，结果可复用。** 指标的计算方式、筛选维度和时间范围由数据同学维护，提问时自动套用。
- **结果能看、能留、能带走。** 查询结果带表格和图表，可以钉到看板，也可以导出。
- **不懂的概念可以先问。** 知识检索优先从已上传的文档里找答案；没有相关文档时，再给出一般性解释。
- **常用分析可以做成技能。** 通过 `/技能名` 调用已经启用的分析能力，不必每次从头描述。

## 技术栈


| 部分  | 技术                                       |
| --- | ---------------------------------------- |
| 后端  | Python 3.11、FastAPI、LangGraph、SQLAlchemy |
| 前端  | Vue 3、TypeScript、Vite、Ant Design Vue     |
| 元数据 | MySQL 8                                  |
| 缓存  | Redis                                    |
| 向量  | ChromaDB（默认）或 Milvus                     |
| 分析库 | 在后台接入的数据源，例如 ClickHouse                  |


## 仓库结构

```text
.
├── data-agent-backend/     # API、指标编译、对话编排
├── data-agent-frontend/    # 对话、知识库、看板、后台
├── Dockerfile              # 前后端打进同一个镜像
├── docker-compose.yml      # MySQL、Redis 和应用
└── .env.example            # 配置模板
```

## 环境要求

- Python 3.11+
- Node.js 20+
- MySQL 8+
- Redis
- 可用的大模型 API Key
- 部署时需要 Docker 与 Docker Compose

本地开发可以分别启动前后端。Docker 部署会在容器里带上 MySQL 和 Redis。

## 配置

配置只认仓库根目录的 `.env`。本地启动和 `docker compose` 读的是同一份。

```bash
cp .env.example .env
```

至少填写：


| 变量                    | 说明                       |
| --------------------- | ------------------------ |
| `LLM_API_KEY`         | 大模型密钥                    |
| `LLM_MODEL`           | 对话模型                     |
| `LLM_EMBEDDING_MODEL` | 向量模型。不填则使用供应商默认模型        |
| `MYSQL_PASSWORD`      | 元数据库密码。模板默认是 `dataagent` |
| `JWT_SECRET_KEY`      | 签发令牌的密钥。生产环境必须更换         |


`.env` 已被 git 忽略，不要把密钥提交进仓库。

## 本地开发

先准备好 MySQL 和 Redis，并确认 `.env` 里的地址指向它们。

后端：

```bash
cd data-agent-backend
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Windows 也可以在 `data-agent-backend` 目录执行 `.\start_dev.ps1`。

前端：

```bash
cd data-agent-frontend
npm install
npm run dev
```

开发服务器默认是 `http://localhost:3000`，并把 `/api` 代理到 `http://localhost:8000`。代理地址由 `data-agent-frontend/.env.development` 里的 `VITE_API_PROXY_TARGET` 控制。

接口文档：`http://localhost:8000/docs`。

## 使用

1. 打开后台，接入数据源并测试连接。连接成功后会同步表和字段。
2. 用主表创建一个语义模型。
3. 在该模型上创建指标：填写计算表达式，选择可用维度和时间维度。
4. 在对话页用指标的中文名或别名提问。例如：「查询 11 月 24 日，游戏 ID 为 200073 的注册用户数」。

命中指标后，模型只从问题里抽出过滤条件和分组维度，SQL 由指标定义编译出来。问题里的日期会落到指标的时间维度上。没有命中指标时，才会按数据目录生成 SQL。

常用页面：


| 路径                                       | 页面     |
| ---------------------------------------- | ------ |
| `/dataAgentManage/chat`                  | 数据分析对话 |
| `/dataAgentManage/knowledge-search`      | 知识检索   |
| `/dataAgentManage/dashboard`             | 看板     |
| `/dataAgentManage/admin/datasources`     | 数据源    |
| `/dataAgentManage/admin/semantic-models` | 语义模型   |
| `/dataAgentManage/admin/metrics`         | 指标     |


## 部署

在仓库根目录执行：

```bash
cp .env.example .env
# 编辑 .env，至少填写 LLM_API_KEY
docker compose up -d --build
```

Compose 会启动 MySQL、Redis 和应用。应用容器内的数据库和缓存地址会被改成 `mysql` 和 `redis`，其余配置仍使用这份 `.env`。

浏览器打开 `http://localhost:8000`。页面和 `/api/v1` 由同一个服务提供。

只构建镜像：

```bash
docker build -t data-agent .
docker run --env-file .env -p 8000:8000 data-agent
```

单独运行镜像时，需要自行提供 `.env` 里配置的 MySQL 和 Redis。

## 进一步阅读

- [后端说明](data-agent-backend/README.md)
- [前端说明](data-agent-frontend/README.md)

