"""add data_source_type to sql_templates

Revision ID: 004_add_datasource_to_sql_templates
Revises: 003_fix_extra_data_type
Create Date: 2026-04-22
"""
from alembic import op
import sqlalchemy as sa

revision = '004_add_datasource_to_sql_templates'
down_revision = '003_fix_extra_data_type'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'sql_templates',
        sa.Column(
            'data_source_type',
            sa.String(32),
            nullable=False,
            server_default='clickhouse',
            comment='执行数据源类型，如 clickhouse / dli',
        ),
    )


def downgrade():
    op.drop_column('sql_templates', 'data_source_type')
