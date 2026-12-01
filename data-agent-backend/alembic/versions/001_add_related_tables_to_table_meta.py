"""add related_tables column to table_meta

Revision ID: 001_add_related_tables
Revises:
Create Date: 2026-03-10
"""
from alembic import op
import sqlalchemy as sa

revision = "001_add_related_tables"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "table_meta",
        sa.Column(
            "related_tables",
            sa.String(1024),
            nullable=True,
            server_default="",
            comment="关联维表ID列表，JSON数组格式，如 [2,5,8]",
        ),
    )


def downgrade() -> None:
    op.drop_column("table_meta", "related_tables")
