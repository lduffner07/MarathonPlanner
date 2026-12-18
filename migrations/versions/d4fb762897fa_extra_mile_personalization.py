"""extra mile personalization

Revision ID: d4fb762897fa
Revises: 53a6dce7647d
Create Date: 2026-12-17 16:26:08.400953

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd4fb762897fa'
down_revision: Union[str, Sequence[str], None] = '53a6dce7647d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('training_plans', schema=None) as batch_op:
        batch_op.add_column(sa.Column('display_name', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('race_name', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('race_location', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('motivation', sa.String(), nullable=True))



def downgrade() -> None:
    """Use native DROP COLUMN to avoid replacing a referenced parent table."""
    for name in ("motivation", "race_location", "race_name", "display_name"):
        op.drop_column("training_plans", name)
