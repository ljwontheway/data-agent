"""fix extra_data column type to MEDIUMTEXT

Revision ID: 003_fix_extra_data_type
Revises: 002_add_skill_definitions
Create Date: 2026-04-17 12:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "003_fix_extra_data_type"
down_revision: Union[str, None] = "002_add_skill_definitions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Change extra_data from TEXT to MEDIUMTEXT (16MB max)
    op.execute("ALTER TABLE chat_messages MODIFY COLUMN extra_data MEDIUMTEXT DEFAULT '{}' COMMENT '附加JSON: SQL, chart config, etc.'")


def downgrade() -> None:
    # Revert to TEXT (64KB max) - may truncate data
    op.execute("ALTER TABLE chat_messages MODIFY COLUMN extra_data TEXT DEFAULT '{}' COMMENT '附加JSON: SQL, chart config, etc.'")
