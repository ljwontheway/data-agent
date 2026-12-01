"""Custom Prometheus business metrics.

All counters / histograms defined here are automatically registered in the
default ``prometheus_client`` registry and exposed via the ``/metrics``
endpoint set up by ``prometheus_fastapi_instrumentator``.
"""

from prometheus_client import Counter, Histogram, Gauge

# --- Chat ---
chat_requests_total = Counter(
    "chat_requests_total",
    "Total chat requests",
    ["status"],
)
chat_duration_seconds = Histogram(
    "chat_duration_seconds",
    "End-to-end chat request duration",
    buckets=[0.5, 1, 2, 5, 10, 30, 60, 120],
)
active_sessions = Gauge(
    "active_sessions",
    "Number of active chat sessions",
)

# --- LLM ---
llm_requests_total = Counter(
    "llm_requests_total",
    "Total LLM API calls",
    ["model", "provider", "status"],
)
llm_duration_seconds = Histogram(
    "llm_duration_seconds",
    "LLM API call duration in seconds",
    ["model"],
    buckets=[0.5, 1, 2, 5, 10, 30, 60],
)
llm_token_usage = Counter(
    "llm_token_usage_total",
    "LLM token consumption",
    ["model", "type"],
)

# --- Skill ---
skill_executions_total = Counter(
    "skill_executions_total",
    "Skill execution count",
    ["skill_name", "status"],
)
skill_duration_seconds = Histogram(
    "skill_duration_seconds",
    "Skill execution duration in seconds",
    ["skill_name"],
)

# --- SQL ---
sql_queries_total = Counter(
    "sql_queries_total",
    "SQL queries executed against data sources",
    ["datasource", "status"],
)
sql_duration_seconds = Histogram(
    "sql_duration_seconds",
    "SQL query execution duration in seconds",
    ["datasource"],
)
