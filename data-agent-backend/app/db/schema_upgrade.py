"""Add columns introduced by the open-source semantic query path.

create_all() creates missing tables but does not alter existing ones.
"""

from __future__ import annotations

from sqlalchemy import inspect, text
from loguru import logger

from app.db.mysql import engine


_COLUMNS = {
    "data_sources": {
        "connection_url": "VARCHAR(1024) NOT NULL DEFAULT ''",
        "last_test_ok": "TINYINT(1) NOT NULL DEFAULT 0",
        "last_test_message": "VARCHAR(512) NOT NULL DEFAULT ''",
    },
    "metric_definitions": {
        "data_source_id": "INT NULL",
        "model_id": "INT NULL",
        "aliases": "TEXT",
        "expr": "TEXT",
        "metric_filter": "TEXT",
        "depends_on": "TEXT",
        "time_dimension": "VARCHAR(128) NOT NULL DEFAULT ''",
        "available_dimensions": "TEXT",
    },
    "dashboard_panels": {
        "data_source_id": "INT NULL",
    },
    "dimension_definitions": {
        "data_source_id": "INT NULL",
        "aliases": "TEXT",
        "source_table": "VARCHAR(256) NOT NULL DEFAULT ''",
        "column_name": "VARCHAR(256) NOT NULL DEFAULT ''",
        "dim_type": "VARCHAR(32) NOT NULL DEFAULT 'CATEGORICAL'",
        "time_precision": "VARCHAR(32) NOT NULL DEFAULT ''",
        "dict_items": "TEXT",
    },
}


def ensure_semantic_schema() -> None:
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in _COLUMNS.items():
            if table not in existing_tables:
                continue
            present = {col["name"] for col in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name in present:
                    continue
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                logger.info(f"Added column {table}.{name}")
