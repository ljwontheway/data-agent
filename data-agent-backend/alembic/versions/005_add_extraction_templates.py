"""add extraction_templates table

Revision ID: 005_add_extraction_templates
Revises: 004_add_datasource_to_sql_templates
Create Date: 2026-05-27
"""
from alembic import op
import sqlalchemy as sa

revision = '005_add_extraction_templates'
down_revision = '004_add_datasource_to_sql_templates'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'extraction_templates',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(256), nullable=False, comment='模板标识'),
        sa.Column('name_cn', sa.String(256), server_default='', nullable=False),
        sa.Column('description', sa.Text(), server_default='', nullable=False),
        sa.Column('template_sql', sa.Text(), server_default='', nullable=False),
        sa.Column('variables_schema', sa.Text(), server_default='', nullable=False),
        sa.Column(
            'data_source_type',
            sa.String(32),
            server_default='dli',
            nullable=False,
            comment='clickhouse / dli',
        ),
        sa.Column('category', sa.String(128), server_default='', nullable=False),
        sa.Column('sort_order', sa.Integer(), server_default='0', nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )


def downgrade():
    op.drop_table('extraction_templates')
