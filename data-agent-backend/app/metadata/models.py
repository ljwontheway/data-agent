"""ORM models for metadata management stored in MySQL."""

import datetime
from sqlalchemy import String, Text, Integer, Boolean, DateTime, ForeignKey, Index
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship
from zoneinfo import ZoneInfo

from app.db.mysql import Base


BEIJING_TZ = ZoneInfo("Asia/Shanghai")


def beijing_now() -> datetime.datetime:
    """Return current Beijing time as naive datetime for MySQL DateTime."""
    return datetime.datetime.now(BEIJING_TZ).replace(tzinfo=None)


class DataSource(Base):
    """Registered data sources (ClickHouse clusters, DLI projects)."""

    __tablename__ = "data_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, comment="数据源名称")
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="类型: clickhouse / dli")
    host: Mapped[str] = mapped_column(String(256), default="", comment="连接地址")
    port: Mapped[int] = mapped_column(Integer, default=0)
    database: Mapped[str] = mapped_column(String(128), default="")
    username: Mapped[str] = mapped_column(String(128), default="")
    password: Mapped[str] = mapped_column(String(256), default="", comment="加密存储")
    extra_config: Mapped[str] = mapped_column(Text, default="{}", comment="额外配置 JSON")
    connection_url: Mapped[str] = mapped_column(String(1024), default="", comment="连接串")
    last_test_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    last_test_message: Mapped[str] = mapped_column(String(512), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=beijing_now, onupdate=beijing_now
    )

    tables: Mapped[list["TableMeta"]] = relationship(back_populates="data_source", cascade="all, delete-orphan")


class TableMeta(Base):
    """Table-level metadata."""

    __tablename__ = "table_meta"
    __table_args__ = (
        Index("idx_ds_table", "data_source_id", "schema_name", "table_name", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    data_source_id: Mapped[int] = mapped_column(Integer, ForeignKey("data_sources.id"), nullable=False)
    schema_name: Mapped[str] = mapped_column(String(128), default="", comment="库名/schema")
    table_name: Mapped[str] = mapped_column(String(256), nullable=False)
    table_name_cn: Mapped[str] = mapped_column(String(256), default="", comment="中文名")
    description: Mapped[str] = mapped_column(Text, default="", comment="表描述")
    business_domain: Mapped[str] = mapped_column(String(128), default="", comment="业务域")
    related_tables: Mapped[str] = mapped_column(
        String(1024), default="", comment="关联维表ID列表，JSON数组格式，如 [2,5,8]"
    )
    dimension_mappings: Mapped[str] = mapped_column(
        Text, default="",
        comment='维度映射 JSON，如 {"game": {"fact_column": "product_id"}, "channel": {"fact_column": "ch_id"}}',
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=beijing_now, onupdate=beijing_now
    )

    data_source: Mapped["DataSource"] = relationship(back_populates="tables")
    columns: Mapped[list["ColumnMeta"]] = relationship(back_populates="table", cascade="all, delete-orphan")


class ColumnMeta(Base):
    """Column-level metadata."""

    __tablename__ = "column_meta"
    __table_args__ = (
        Index("idx_table_col", "table_id", "column_name", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    table_id: Mapped[int] = mapped_column(Integer, ForeignKey("table_meta.id"), nullable=False)
    column_name: Mapped[str] = mapped_column(String(256), nullable=False)
    column_type: Mapped[str] = mapped_column(String(64), default="")
    column_name_cn: Mapped[str] = mapped_column(String(256), default="", comment="中文名")
    description: Mapped[str] = mapped_column(Text, default="")
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否敏感字段")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)

    table: Mapped["TableMeta"] = relationship(back_populates="columns")


class MetricDefinition(Base):
    """Business metric definitions with SQL calculation logic.

    metric_type:
      - atomic:  single aggregation on one table, e.g. uniqHLL12(a.uid)
      - derived: formula over other metrics, e.g. {pay_users}/{dau}*100
      - complex: multi-table with JOINs / Jinja2 variables (retention, ROI …)
    """

    __tablename__ = "metric_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(256), unique=True, nullable=False, comment="指标名称")
    name_cn: Mapped[str] = mapped_column(String(256), default="", comment="中文名")
    description: Mapped[str] = mapped_column(Text, default="", comment="口径说明")
    sql_expression: Mapped[str] = mapped_column(Text, default="", comment="SQL计算表达式，计算的真相来源")
    related_tables: Mapped[str] = mapped_column(Text, default="", comment="兼容保留字段")
    business_domain: Mapped[str] = mapped_column(String(128), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    metric_type: Mapped[str] = mapped_column(
        String(32), default="atomic", comment="atomic | derived | complex"
    )
    aggregation: Mapped[str] = mapped_column(
        String(128), default="", comment="聚合函数，如 uniqHLL12, sum"
    )
    field_expression: Mapped[str] = mapped_column(
        String(512), default="", comment="聚合字段表达式，如 a.uid"
    )
    filter_condition: Mapped[str] = mapped_column(
        String(1024), default="", comment="指标级过滤条件，如 a.is_valid = 1"
    )
    formula: Mapped[str] = mapped_column(
        String(1024), default="", comment="derived 公式，如 {pay_users} / {dau} * 100"
    )
    join_clause: Mapped[str] = mapped_column(
        Text, default="", comment="complex 类型额外 JOIN 子句"
    )
    variables: Mapped[str] = mapped_column(
        Text, default="", comment='Jinja2 变量 JSON，如 {"N": {"type": "int", "default": 7}}'
    )
    source_tables: Mapped[str] = mapped_column(
        Text, default="", comment='来源表 JSON 数组，如 ["dw.fact_register", "dw.fact_login"]'
    )
    time_column: Mapped[str] = mapped_column(
        String(256), default="", comment="时间列，如 a.stat_date"
    )
    data_source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    aliases: Mapped[str] = mapped_column(Text, default="", comment="别名 JSON 数组")
    expr: Mapped[str] = mapped_column(Text, default="", comment="聚合或公式表达式")
    metric_filter: Mapped[str] = mapped_column(Text, default="", comment="FILTER 固定条件")
    depends_on: Mapped[str] = mapped_column(Text, default="", comment="依赖指标 JSON")
    time_dimension: Mapped[str] = mapped_column(String(128), default="")
    available_dimensions: Mapped[str] = mapped_column(Text, default="", comment="可用维度 JSON")

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=beijing_now, onupdate=beijing_now
    )


class BusinessGlossary(Base):
    """Business term to technical field mapping."""

    __tablename__ = "business_glossary"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    term: Mapped[str] = mapped_column(String(256), nullable=False, comment="业务术语")
    mapped_field: Mapped[str] = mapped_column(String(512), default="", comment="映射字段 table.column")
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)


class SQLExample(Base):
    """Curated NL-to-SQL examples for few-shot prompting."""

    __tablename__ = "sql_examples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question: Mapped[str] = mapped_column(Text, nullable=False, comment="自然语言问题")
    sql: Mapped[str] = mapped_column(Text, nullable=False, comment="对应SQL")
    data_source_type: Mapped[str] = mapped_column(String(32), default="clickhouse")
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[int] = mapped_column(Integer, default=0, comment="用户评分")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)


class ChatSession(Base):
    """User chat sessions for conversation history."""

    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(128), default="")
    title: Mapped[str] = mapped_column(String(256), default="新对话")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=beijing_now, onupdate=beijing_now
    )

    messages: Mapped[list["ChatMessage"]] = relationship(back_populates="session", cascade="all, delete-orphan")


class ChatMessage(Base):
    """Individual messages within a chat session."""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("chat_sessions.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, comment="user / assistant / system")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    message_type: Mapped[str] = mapped_column(String(32), default="text", comment="text/sql/chart/table/error")
    extra_data: Mapped[str] = mapped_column(MEDIUMTEXT, default="{}", comment="附加JSON: SQL, chart config, etc.")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)

    session: Mapped["ChatSession"] = relationship(back_populates="messages")


class KnowledgeDocument(Base):
    """Uploaded knowledge-base documents for RAG Q&A."""

    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(512), nullable=False, comment="原始文件名")
    file_type: Mapped[str] = mapped_column(String(32), default="md", comment="文件类型: md / txt")
    title: Mapped[str] = mapped_column(String(512), default="", comment="文档标题")
    category: Mapped[str] = mapped_column(String(128), default="", comment="分类标签")
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, comment="切片数量")
    char_count: Mapped[int] = mapped_column(Integer, default=0, comment="总字符数")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=beijing_now, onupdate=beijing_now
    )

    chunks: Mapped[list["DocumentChunk"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocumentChunk(Base):
    """Individual text chunks from a knowledge document, each vectorised separately."""

    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(Integer, ForeignKey("knowledge_documents.id"), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, comment="切片在文档中的序号")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="切片文本内容")
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)

    document: Mapped["KnowledgeDocument"] = relationship(back_populates="chunks")


class SkillDefinition(Base):
    """Registered skill definitions synchronised with the filesystem."""

    __tablename__ = "skill_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, comment="Skill 唯一标识，对应目录名")
    display_name: Mapped[str] = mapped_column(String(256), default="", comment="展示名称")
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(64), default="custom", comment="分类: analysis/monitoring/export/etl/custom")
    version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    config_json: Mapped[str] = mapped_column(Text, default="{}", comment="运行时配置 JSON")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=beijing_now, onupdate=beijing_now
    )


class DimensionDefinition(Base):
    """Reusable dimension definitions for the semantic layer."""

    __tablename__ = "dimension_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, comment="维度标识，如 game")
    name_cn: Mapped[str] = mapped_column(String(256), default="", comment="中文名，如 游戏")
    dim_table: Mapped[str] = mapped_column(String(256), default="", comment="维表全名，如 dim.dim_game")
    dim_key: Mapped[str] = mapped_column(String(128), default="", comment="维表主键，如 game_id")
    dim_label: Mapped[str] = mapped_column(String(128), default="", comment="维表中文名字段，如 game_name")
    description: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    data_source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    aliases: Mapped[str] = mapped_column(Text, default="")
    source_table: Mapped[str] = mapped_column(String(256), default="")
    column_name: Mapped[str] = mapped_column(String(256), default="")
    dim_type: Mapped[str] = mapped_column(String(32), default="CATEGORICAL", comment="TIME | CATEGORICAL | DICT")
    time_precision: Mapped[str] = mapped_column(String(32), default="")
    dict_items: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=beijing_now, onupdate=beijing_now
    )


class SemanticModel(Base):
    """Business model: one fact table plus declared joins."""

    __tablename__ = "semantic_models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(256), default="")
    aliases: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    data_source_id: Mapped[int] = mapped_column(Integer, ForeignKey("data_sources.id"), nullable=False)
    primary_table: Mapped[str] = mapped_column(String(256), default="")
    joins_json: Mapped[str] = mapped_column(Text, default="[]")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=beijing_now, onupdate=beijing_now
    )


class SQLTemplate(Base):
    """Configurable SQL templates for deterministic L1 generation.

    Templates are stored in DB and managed via API — no code change
    or restart needed to add / modify templates.
    """

    __tablename__ = "sql_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(256), unique=True, nullable=False, comment="模板标识，如 game_monthly_report")
    name_cn: Mapped[str] = mapped_column(String(256), default="", comment="中文名")
    description: Mapped[str] = mapped_column(Text, default="", comment="场景描述（向量化用）")
    example_questions: Mapped[str] = mapped_column(Text, default="", comment="示例问题 JSON 数组（向量化用）")
    output_metrics: Mapped[str] = mapped_column(Text, default="", comment='输出指标 JSON 数组，如 ["dau", "pay_rate"]')
    template_sql: Mapped[str] = mapped_column(Text, default="", comment="Jinja2 SQL 模板")
    variables_schema: Mapped[str] = mapped_column(Text, default="", comment="变量定义 JSON")
    business_domain: Mapped[str] = mapped_column(String(128), default="")
    data_source_type: Mapped[str] = mapped_column(String(32), default="clickhouse", comment="执行数据源类型，如 clickhouse / dli")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=beijing_now, onupdate=beijing_now
    )


class DashboardPanel(Base):
    """Pinned chart panels on the dashboard."""

    __tablename__ = "dashboard_panels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(128), default="")
    title: Mapped[str] = mapped_column(String(256), default="")
    chart_config: Mapped[str] = mapped_column(Text, default="{}", comment="ECharts JSON config")
    sql: Mapped[str] = mapped_column(Text, default="")
    data_source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_source_type: Mapped[str] = mapped_column(String(32), default="clickhouse")
    layout: Mapped[str] = mapped_column(Text, default="{}", comment="grid layout position JSON")
    refresh_interval: Mapped[int] = mapped_column(Integer, default=0, comment="自动刷新间隔秒, 0=不刷新")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=beijing_now)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=beijing_now, onupdate=beijing_now
    )
