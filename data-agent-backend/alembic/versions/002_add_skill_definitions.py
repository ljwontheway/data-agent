"""add skill_definitions table

Revision ID: 002_add_skill_definitions
Revises: 001_add_related_tables
Create Date: 2026-03-19
"""
from alembic import op
import sqlalchemy as sa

revision = "002_add_skill_definitions"
down_revision = "001_add_related_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "skill_definitions",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(128), unique=True, nullable=False, comment="Skill 唯一标识"),
        sa.Column("display_name", sa.String(256), server_default="", comment="展示名称"),
        sa.Column("description", sa.Text, server_default=""),
        sa.Column("category", sa.String(64), server_default="custom", comment="分类"),
        sa.Column("version", sa.String(32), server_default="1.0.0"),
        sa.Column("is_enabled", sa.Boolean, server_default=sa.text("1")),
        sa.Column("config_json", sa.Text, server_default="{}"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now(), onupdate=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("skill_definitions")
