from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings
from typing import Optional
from sqlalchemy.engine import URL

# 本地和 Docker 都读仓库根目录的 .env。模板是仓库根目录的 .env.example。
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    APP_NAME: str = "Data Agent"
    APP_VERSION: str = "1.0.0"
    # DEBUG only controls developer-friendly diagnostics such as colorful console
    # output, backtraces and variable inspection. It does not decide file logging.
    DEBUG: bool = True
    LOG_LEVEL: Optional[str] = None
    LOG_TO_STDERR: bool = True
    LOG_STDERR_JSON: Optional[bool] = None
    LOG_TO_FILE: Optional[bool] = None
    LOG_FILE_PATH: str = "logs/app_{time:YYYY-MM-DD}.log"
    LOG_FILE_LEVEL: Optional[str] = None
    LOG_FILE_ROTATION: str = "00:00"
    LOG_FILE_RETENTION: str = "30 days"
    LOG_FILE_COMPRESSION: str = "gz"
    REQUEST_LOG_SILENT_PATHS: str = "/health,/ready,/metrics"
    SQL_LOG_TO_FILE: Optional[bool] = None
    SQL_LOG_FILE_PATH: str = "logs/sql_{time:YYYY-MM-DD}.log"
    SQL_LOG_LEVEL: Optional[str] = None
    SQL_LOG_FILE_ROTATION: str = "00:00"
    SQL_LOG_FILE_RETENTION: str = "30 days"
    SQL_LOG_FILE_COMPRESSION: str = "gz"

    # FastAPI
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    API_PREFIX: str = "/api/v1"

    # MySQL metadata store
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "root"
    MYSQL_PASSWORD: str = ""
    MYSQL_DATABASE: str = "data_agent"

    @property
    def MYSQL_URL(self) -> URL:
        return URL.create(
            drivername="mysql+pymysql",
            username=self.MYSQL_USER,
            password=self.MYSQL_PASSWORD,
            host=self.MYSQL_HOST,
            port=self.MYSQL_PORT,
            database=self.MYSQL_DATABASE,
            query={"charset": "utf8mb4"},
        )

    # Datart User Database (separate from metadata MySQL)
    DATART_MYSQL_HOST: str = "localhost"
    DATART_MYSQL_PORT: int = 3306
    DATART_MYSQL_USER: str = "root"
    DATART_MYSQL_PASSWORD: str = ""
    DATART_MYSQL_DATABASE: str = ""

    @property
    def DATART_MYSQL_URL(self) -> URL:
        return URL.create(
            drivername="mysql+pymysql",
            username=self.DATART_MYSQL_USER,
            password=self.DATART_MYSQL_PASSWORD,
            host=self.DATART_MYSQL_HOST,
            port=self.DATART_MYSQL_PORT,
            database=self.DATART_MYSQL_DATABASE,
            query={"charset": "utf8mb4"},
        )

    # ClickHouse
    CLICKHOUSE_HOST: str = "localhost"
    CLICKHOUSE_PORT: int = 9000
    CLICKHOUSE_USER: str = "default"
    CLICKHOUSE_PASSWORD: str = ""
    CLICKHOUSE_DATABASE: str = "default"

    # Huawei Cloud DLI
    DLI_ENDPOINT: str = ""
    DLI_PROJECT_ID: str = ""
    DLI_AK: str = ""
    DLI_SK: str = ""
    DLI_QUEUE_NAME: str = "default"
    DLI_DATABASE: str = "default"
    # Optional: region override, default derived from DLI_ENDPOINT (e.g. cn-north-4)
    DLI_REGION: str = ""
    # Optional: use a pre-issued IAM token (password auth) for REST calls instead of AK/SK SDK
    DLI_TOKEN: str = ""
    # Optional: OBS path for exporting DLI query results >1000 rows, e.g. obs://bucket/dli-export
    DLI_EXPORT_OBS_PATH: str = ""
    # Optional: OBS endpoint, default https://obs.{DLI_REGION}.myhuaweicloud.com
    OBS_ENDPOINT: str = ""

    # LLM Provider
    # Supported: dashscope / openai / openrouter / deepseek / zhipu / moonshot / custom
    LLM_PROVIDER: str = "dashscope"
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = ""
    LLM_MODEL: str = ""
    LLM_FAST_MODEL: str = ""
    LLM_EMBEDDING_MODEL: str = ""

    # Separate embedding provider (optional, falls back to LLM_PROVIDER)
    LLM_EMBEDDING_PROVIDER: str = ""
    LLM_EMBEDDING_API_KEY: str = ""
    LLM_EMBEDDING_BASE_URL: str = ""

    # Legacy Qwen / DashScope config (backward compatible)
    DASHSCOPE_API_KEY: str = ""
    QWEN_MODEL: str = "qwen-max"
    QWEN_FAST_MODEL: str = "qwen-turbo"
    QWEN_EMBEDDING_MODEL: str = "text-embedding-v3"

    # Vector store backend: "chroma" or "milvus"
    VECTOR_STORE_TYPE: str = "chroma"

    # ChromaDB (embedded mode)
    CHROMA_PERSIST_DIR: str = "./chroma_data"

    # Milvus vector DB (kept for production switch)
    MILVUS_HOST: str = "localhost"
    MILVUS_PORT: int = 19530
    MILVUS_USER: str = ""
    MILVUS_PASSWORD: str = ""
    MILVUS_DATABASE: str = "default"

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: Optional[str] = None

    # Object storage
    STORAGE_TYPE: str = "oss"
    STORAGE_BUCKET: str = ""
    OSS_ENDPOINT: str = ""
    OSS_ACCESS_KEY_ID: str = ""
    OSS_ACCESS_KEY_SECRET: str = ""
    OSS_OBJECT_PREFIX: str = "exports/"
    OSS_PRESIGN_EXPIRES_SECONDS: int = 3600

    @field_validator("REDIS_PASSWORD", mode="before")
    @classmethod
    def normalize_redis_password(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if isinstance(v, str):
            v = v.strip()
            return v if v else None
        return v

    # Auth / SSO
    SSO_ENABLED: bool = False
    SSO_ENDPOINT: str = ""
    SSO_CLIENT_ID: str = ""
    SSO_CLIENT_SECRET: str = ""
    JWT_SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 480

    # OpenTelemetry Trace
    OTEL_COLLECTOR_ENDPOINT: str = ""
    OTEL_SERVICE_NAME: str = "data-agent-backend"
    ENV: str = "dev"

    # Safety
    SQL_MAX_ROWS: int = 10000
    SQL_TIMEOUT_SECONDS: int = 60
    SQL_MAX_JOIN_COUNT: int = 10
    SQL_MAX_SUBQUERY_DEPTH: int = 5
    SQL_MAX_UNION_BRANCHES: int = 5
    SQL_ALLOW_CROSS_JOIN: bool = False
    SQL_REQUIRE_WHERE_CLAUSE: bool = True
    SQL_MAX_CONCURRENT: int = 10
    SQL_MAX_QUEUE_WAITERS: int = 20
    SQL_QUEUE_TIMEOUT: int = 30
    SQL_MAX_MEMORY_BYTES: int = 5_000_000_000
    SQL_MAX_ROWS_TO_READ: int = 500_000_000
    SQL_MAX_BYTES_TO_READ: int = 10_000_000_000
    SQL_MAX_RESULT_BYTES: int = 100_000_000
    SQL_MAX_ROWS_IN_JOIN: int = 100_000_000
    SQL_EXTERNAL_SORT_BYTES: int = 1_000_000_000
    SQL_EXTERNAL_GROUP_BY_BYTES: int = 1_000_000_000
    SQL_CIRCUIT_BREAKER_MAX_ESTIMATED_MEMORY_BYTES: int = 8_000_000_000

    # Feature toggles
    # When false, queries that don't match any SQL template will return a friendly hint
    # instead of falling back to LLM-based SQL generation (which is slow and unstable).
    LLM_SQL_GENERATION_ENABLED: bool = False

    # Intent summary for template matching: when enabled and session_history exists,
    # LLM extracts a concise intent summary from the conversation context before
    # generating the embedding for vector search. Improves multi-turn hit rates.
    INTENT_SUMMARY_ENABLED: bool = True

    # Default data source for LLM-generated SQL (when no template is matched).
    # Can be overridden via .env: DEFAULT_DATA_SOURCE=dli
    DEFAULT_DATA_SOURCE: str = "clickhouse"
    QUERY_CACHE_TTL_SECONDS: int = 7200
    EXPORT_TASK_TTL_HOURS: int = 48
    SKILL_DISPATCH_THRESHOLD: float = 0.85
    ENABLE_LLM_INTENT_DISPATCH: bool = False

    model_config = {"env_file": str(_ENV_FILE), "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
