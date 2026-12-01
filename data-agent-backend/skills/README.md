# Data-Agent Skills 开发指南

## 概述

Skills 是 Data-Agent 的可插拔扩展机制，每个 Skill 是一个独立的 Python 包，实现特定的业务分析能力。

## 目录结构

```
data-agent-backend/skills/
├── __init__.py
├── README.md                    # 本文件
├── retention_analysis/          # 示例 Skill: 留存分析
│   ├── manifest.yaml            # Skill 元信息声明（必须）
│   ├── __init__.py
│   └── handler.py               # Skill 执行逻辑（必须）
└── your_new_skill/              # 你的新 Skill
    ├── manifest.yaml
    ├── __init__.py
    └── handler.py
```

## 快速开始

### 1. 创建 Skill 目录

```bash
mkdir data-agent-backend/skills/my_skill
```

### 2. 编写 manifest.yaml

```yaml
name: my_skill                   # 唯一标识（与目录名一致）
display_name: 我的技能              # 展示名称
version: "1.0.0"
description: 这是一个示例 Skill
author: your-name
category: analysis               # analysis / monitoring / export / etl / tool / custom

intent:
  keywords: ["关键词1", "关键词2"]   # 帮助意图识别的触发词
  description: "当用户想要 XXX 时触发此 Skill"
  examples:                      # 示例用户输入
    - "帮我分析 XXX"
    - "看一下 YYY"

parameters:                      # Skill 接受的参数
  - name: param1
    type: string                 # string / date / enum / date_range / string_array / number
    required: true
    description: 参数描述
  - name: param2
    type: enum
    options: ["选项A", "选项B"]
    required: false
    default: "选项A"
    description: 可选参数

data_sources: ["clickhouse"]     # 需要的数据源
permissions: ["query"]           # 所需权限
response_type: query_result      # text / query_result / export / custom
```

### 3. 实现 handler.py

```python
from app.skills.base import BaseSkill, SkillContext, SkillResult


class MySkillHandler(BaseSkill):

    def execute(self, ctx: SkillContext) -> SkillResult:
        # ctx.parameters 包含 LLM 提取的参数
        param1 = ctx.parameters.get("param1", "")

        # 使用 self.run_query() 执行 SQL
        sql = f"SELECT ... WHERE col = '{param1}'"
        result = self.run_query(ctx, sql)

        if not result.get("success"):
            return SkillResult(
                success=False,
                response_text=f"查询失败: {result.get('error')}",
                response_type="error",
                error=result.get("error", ""),
            )

        # 使用 self.call_llm() 调用大模型做辅助推理
        # summary = self.call_llm(prompt="总结以下数据...", ...)

        return SkillResult(
            success=True,
            response_text="分析完成",
            response_type="query_result",
            response_data={
                "sql": sql,
                "columns": result.get("columns", []),
                "data": result.get("data", []),
                "row_count": result.get("row_count", 0),
            },
        )
```

### 4. 注册生效

在管理后台点击「重新加载 Skills」，或重启后端服务。系统会自动扫描 `data-agent-backend/skills/` 目录并注册新 Skill。

## BaseSkill 提供的工具方法

| 方法 | 说明 |
|------|------|
| `self.run_query(ctx, sql)` | 执行 SQL 查询，自动选择 ClickHouse/DLI |
| `self.call_llm(prompt, system_prompt)` | 调用通义千问做辅助推理 |
| `self.manifest` | 访问当前 Skill 的 manifest 定义 |

## SkillContext 字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `user_message` | str | 用户原始输入 |
| `parameters` | dict | LLM 从用户消息中提取的结构化参数 |
| `db` | Session | MySQL 数据库会话 |
| `data_source` | str | 数据源类型 (clickhouse/dli) |
| `history` | list[dict] | 会话历史 |
| `request_id` | str | 请求跟踪 ID |

## SkillResult 字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `success` | bool | 是否成功 |
| `response_text` | str | 返回给用户的文字说明 |
| `response_type` | str | text / query_result / export / error |
| `response_data` | dict | 附加数据（表格、图表配置等） |
| `error` | str | 错误信息 |

## 参数类型说明

| 类型 | 说明 | 示例值 |
|------|------|--------|
| `string` | 任意字符串 | "北京" |
| `date` | 日期 | "2026-03-01" |
| `date_range` | 日期范围 | "最近7天" |
| `enum` | 枚举（需配合 options） | "选项A" |
| `number` | 数字 | 100 |
| `string_array` | 字符串数组 | ["渠道", "平台"] |

## 管理后台

Skills 可在管理后台的「Skills」Tab 中管理：
- 查看所有已注册 Skill 及其状态
- 启用/禁用单个 Skill（会触发 Agent Graph 重建）
- 查看 Skill 详细参数定义
- 重新加载所有 Skills
