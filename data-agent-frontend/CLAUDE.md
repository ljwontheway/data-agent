# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 技术栈

- Vue 3 + TypeScript + Vite
- Ant Design Vue 4 (UI 组件库)
- Vue Router 4 (前端路由)
- ECharts 6 + vue-echarts 8 (数据可视化)
- Axios (HTTP 请求)
- Monaco Editor (@guolao/vue-monaco-editor)

## 常用命令

```bash
npm install          # 安装依赖
npm run dev          # 启动开发服务器 (http://localhost:3000)
npm run build        # 生产构建 (vue-tsc + vite)
npm run preview      # 预览构建产物
```

没有测试框架配置，项目暂无单元测试或 E2E 测试。

## 项目结构

```
src/
├── pages/           # 页面组件
│   ├── Chat/ChatPage.vue         # 智能对话页 (核心功能)
│   ├── Dashboard/DashboardPage.vue  # 数据看板页
│   ├── Admin/AdminPage.vue       # 元数据管理后台 (8 个 tab)
│   └── Knowledge/KnowledgePage.vue  # 知识库管理页
├── components/      # 通用组件
│   ├── ChatMessage/ChatMessage.vue   # 消息气泡 (含 SQL/图表/表格)
│   ├── ChartRenderer/ChartRenderer.vue  # ECharts 图表渲染
│   ├── DataTable/DataTable.vue       # 数据表格
│   └── SQLViewer/SQLViewer.vue       # Monaco SQL 编辑器
├── router/          # 路由配置 (index.ts)
├── services/        # API 请求封装 (api.ts)
├── plugins/         # ECharts 按需引入
└── main.ts          # 应用入口
```

## 路由与页面

路由使用 `createWebHistory`，基础路径由 `VITE_BASE` 环境变量控制：

| 路由 | 页面 | 说明 |
|------|------|------|
| `/` → `/dataAgentManage/chat` | ChatPage | 智能对话，支持选择数据源 (ClickHouse/DLI) |
| `/dataAgentManage/chat` | ChatPage | 同上 |
| `/dataAgentManage/dashboard` | DashboardPage | 数据看板，展示钉选的图表面板 |
| `/dataAgentManage/admin` | AdminPage | 管理后台，含 8 个 tab |
| `/dataAgentManage/knowledge` | KnowledgePage | 知识库文档上传与向量化 |

AdminPage 的 8 个 tab：数据源、表元数据、指标定义、业务词典、SQL 示例、维度定义、SQL 模板、Skills、活跃连接管理。

## API 交互规范

所有 API 请求在 `src/services/api.ts` 统一封装：

- **主 API 基础路径**: `VITE_API_BASE_URL` 或 `/api/data-agent/api/v1`
- **RBAC 菜单 API**: `/api/rbac-server` (独立 axios 实例)
- 请求超时：300s (发送消息 600s)
- Token 获取：从 Cookie `AUTHORIZATION_TOKEN` 读取，自动添加 `Bearer` 前缀
- 错误处理：
  - 401: 清除 localStorage token 并跳转 `/login`
  - 403: 显示"没有权限执行此操作"
  - 5xx: 显示"服务器异常，请稍后重试"
  - 网络错误：显示"网络连接异常，请检查网络"
- 慢请求 (>10s): 输出控制台警告
- 菜单权限：通过 `getUserMenus()` 获取，支持 `VITE_USE_LOCAL_MENU=true` 使用本地兜底菜单

## 开发环境配置

`vite.config.ts` 代理配置：

- `/api` -> `VITE_API_PROXY_TARGET` (默认 `http://localhost:8000`)
- `/ws` -> `ws://localhost:8000`

环境变量：
- `.env`: `VITE_BASE=/`
- `.env.development`: `VITE_USE_LOCAL_MENU=true`, `VITE_API_BASE_URL=/api/v1`, `VITE_API_PROXY_TARGET=http://localhost:8000`
- `.env.production`: `VITE_BASE=/data-agent/`

本地开发需要先启动后端服务：
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## ECharts 配置

在 `src/plugins/echarts.ts` 按需引入：
- 渲染器：CanvasRenderer
- 图表类型：Bar, Line, Pie, Scatter, Radar, Heatmap
- 组件：Title, Tooltip, Legend, Grid, Dataset, Transform, Toolbox, DataZoom

## 核心业务模块

### 智能对话 (ChatPage)
- 支持选择数据源 (ClickHouse / DLI)
- 消息类型：文本、query_result (含 SQL + 数据表格 + ECharts 图表)
- 快捷问题预设、历史会话管理、图表钉到看板
- Enter 发送，Shift+Enter 换行

### 元数据管理 (AdminPage)
管理 8 类数据：
- **数据源**: ClickHouse / 华为云 DLI 连接配置
- **表元数据**: 字段详情、关联维表、维度映射、DDL 导入
- **指标定义**: 原子/派生/复合指标，支持 Excel 批量导入
- **业务词典**: 术语到字段的映射
- **SQL 示例**: 问题-SQL 配对，支持 JSON/CSV 批量导入，向量同步
- **维度定义**: 维度表、主键、展示列配置
- **SQL 模板**: Jinja2 模板 SQL，支持变量 schema 和动态输出配置
- **Skills**: 插件式技能管理，支持启用/禁用/重载
- **活跃连接管理**: 运行时 ClickHouse 查询监控与 Kill

### 知识库 (KnowledgePage)
- 支持上传 .md / .txt 文档
- 可配置切片大小和重叠长度
- 支持按分类筛选，查看切片详情
- 全量向量同步功能

### 数据看板 (DashboardPage)
- 使用 vue-echarts 渲染图表面板
- 支持单个面板实时刷新
- 面板可从对话中通过"钉到看板"添加

## TypeScript 配置

严格模式开启 (`strict: true`)，包含 `noUnusedLocals`、`noUnusedParameters`、`erasableSyntaxOnly`。使用 `@vue/tsconfig` 作为基础配置。

## 部署

### Docker
不单独构建前端镜像。仓库根目录的 `Dockerfile` 会执行 `npm run build`，并把 `dist` 放进后端服务的静态目录。

### Kubernetes
使用 Kustomize 管理多环境部署，覆盖位于 `deploy/overlays/`：
- `dev` / `pre` / `prod` / `gray` / `release`
- 每个环境包含 deployment、service、autoscaling 配置

### Nginx
SPA 路由支持 (`try_files $uri /index.html`)，`client_max_body_size 500m`，静态资源 30 天缓存。
