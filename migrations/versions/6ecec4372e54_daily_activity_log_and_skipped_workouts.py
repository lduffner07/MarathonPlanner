"""daily activity log and skipped workouts

Revision ID: 6ecec4372e54
Revises: d4fb762897fa
Create Date: 2026-12-17 16:44:35.388415

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6ecec4372e54'
down_revision: Union[str, Sequence[str], None] = 'd4fb762897fa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('activities',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('miles', sa.Double(), nullable=False),
    sa.Column('duration_seconds', sa.Integer(), nullable=True),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('scheduled_day', sa.Date(), nullable=True),
    sa.Column('scheduled_revision', sa.Integer(), nullable=True),
    sa.Column('effort', sa.String(), nullable=True),
    sa.Column('feeling', sa.String(), nullable=True),
    sa.Column('notes', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(scheduled_day IS NULL) = (scheduled_revision IS NULL)'),
    sa.CheckConstraint('miles > 0 AND (duration_seconds IS NULL OR duration_seconds > 0)'),
    sa.ForeignKeyConstraint(['plan_id', 'scheduled_revision', 'scheduled_day'], ['daily_workouts.plan_id', 'daily_workouts.revision', 'daily_workouts.day'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id'], ['training_plans.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('activities', schema=None) as batch_op:
        batch_op.create_index('ix_activity_date', ['plan_id', 'day'], unique=False)
        batch_op.create_index('ix_activity_schedule', ['plan_id', 'scheduled_day'], unique=False)

    op.create_table('skipped_workouts',
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['plan_id', 'revision', 'day'], ['daily_workouts.plan_id', 'daily_workouts.revision', 'daily_workouts.day'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('plan_id', 'day')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('skipped_workouts')
    with op.batch_alter_table('activities', schema=None) as batch_op:
        batch_op.drop_index('ix_activity_schedule')
        batch_op.drop_index('ix_activity_date')

    op.drop_table('activities')
