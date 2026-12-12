"""initial schema

Revision ID: d3fa43b294ab
Revises:
Create Date: 2026-12-10 06:21:28.472782

"""
from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = 'd3fa43b294ab'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
