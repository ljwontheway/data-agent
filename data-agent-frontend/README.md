
# Data Agent Frontend

Data Agent 的前端应用，基于 Vue 3 + Vite 构建，提供智能对话、知识库管理、看板展示和后台管理界面。

## 技术栈

- Vue 3
- TypeScript
- Vite
- Vue Router
- Ant Design Vue
- ECharts
- Axios
- Monaco Editor

## 页面能力

- `/`：智能对话页
- `/dashboard`：数据看板
- `/knowledge`：知识库管理
- `/admin`：后台配置与元数据管理

## 项目结构

```text
.
├── src/
│   ├── pages/          # 业务页面
│   ├── components/     # 通用组件
│   ├── router/         # 路由定义
│   ├── services/       # API 请求封装
│   ├── plugins/        # ECharts 等插件初始化
│   └── main.ts         # 应用入口
├── public/
├── deploy/             # Kubernetes 部署配置
├── package.json
└── vite.config.ts
```

## 环境要求

- Node.js 20+
- npm 10+
- 可访问的后端服务

## 快速开始

### 1. 安装依赖

```bash
npm install
```

### 2. 启动开发环境

```bash
npm run dev
```

默认访问地址：

- `http://localhost:3000`

## 本地联调

开发服务器已在 `vite.config.ts` 中配置代理：

- `/api` -> `http://localhost:8000`
- `/ws` -> `ws://localhost:8000`

这意味着本地开发时需要先启动后端服务：

```bash
# backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

前端当前通过 `/api/v1` 作为接口基础路径，并附带以下行为：

- 自动携带本地 `token`
- 统一处理 `401`、`403`、`5xx` 和网络错误
- 对超慢请求输出控制台告警

## 生产构建

```bash
npm run build
```

构建产物输出到 `dist/`。

本地预览：

```bash
npm run preview
```

## Docker 部署

页面不单独打镜像。在仓库根目录构建时，前端产物会放进后端镜像的静态目录，由同一个服务提供。

## 与后端协作

前端依赖后端提供以下核心接口域：

- 对话与会话管理
- 元数据管理
- 知识库文档管理
- 看板面板管理
- 技能开关与重载
- 数据导出

如果你将前后端拆成独立仓库，建议：

- 在部署环境中通过网关或 Nginx 统一转发 `/api` 和 `/ws`
- 保持后端 API 前缀 `/api/v1` 不变，减少前端改动
- 在 README 或部署文档中明确约定测试环境和生产环境的后端域名
# Vue 3 + TypeScript + Vite

This template should help get you started developing with Vue 3 and TypeScript in Vite. The template uses Vue 3 `<script setup>` SFCs, check out the [script setup docs](https://v3.vuejs.org/api/sfc-script-setup.html#sfc-script-setup) to learn more.

Learn more about the recommended Project Setup and IDE Support in the [Vue Docs TypeScript Guide](https://vuejs.org/guide/typescript/overview.html#project-setup).

