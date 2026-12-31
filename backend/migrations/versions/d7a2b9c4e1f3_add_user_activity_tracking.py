"""add user activity tracking fields

Revision ID: d7a2b9c4e1f3
Revises: c6f1a8d2b4e7
Create Date: 2026-12-31 09:10:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d7a2b9c4e1f3"
down_revision: Union[str, Sequence[str], None] = "c6f1a8d2b4e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("last_login_ip", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("last_used_ip", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "last_used_ip")
    op.drop_column("users", "last_used_at")
    op.drop_column("users", "last_login_ip")
    op.drop_column("users", "last_login_at")
