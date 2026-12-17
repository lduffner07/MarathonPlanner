"""Initial marathon planner schema

Revision ID: 53a6dce7647d
Revises:
Create Date: 2026-12-17 15:41:30.067817

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '53a6dce7647d'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('training_plans',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('start_date', sa.Date(), nullable=False),
    sa.Column('taper_weeks', sa.Integer(), nullable=False),
    sa.Column('marathon_pace', sa.Double(), nullable=False),
    sa.Column('paces', sa.JSON(), nullable=False),
    sa.CheckConstraint('taper_weeks IN (2, 3)'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('plan_revisions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('report_count', sa.Integer(), nullable=False),
    sa.Column('projected_peak_mileage', sa.Double(), nullable=True),
    sa.Column('scheduled_peak_mileage', sa.Double(), nullable=True),
    sa.Column('projected_peak_long_run', sa.Double(), nullable=True),
    sa.Column('scheduled_peak_long_run', sa.Double(), nullable=True),
    sa.Column('requires_review', sa.Boolean(), nullable=False),
    sa.Column('warnings', sa.JSON(), nullable=False),
    sa.Column('changed_weeks', sa.JSON(), nullable=False),
    sa.CheckConstraint('revision >= 1 AND report_count >= 0'),
    sa.ForeignKeyConstraint(['plan_id'], ['training_plans.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('plan_id', 'revision')
    )
    op.create_table('runner_profiles',
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('experience', sa.String(), nullable=False),
    sa.Column('starting_mileage', sa.Double(), nullable=False),
    sa.Column('desired_peak_mileage', sa.Double(), nullable=False),
    sa.Column('current_long_run', sa.Double(), nullable=False),
    sa.Column('desired_peak_long_run', sa.Double(), nullable=False),
    sa.Column('weeks', sa.Integer(), nullable=False),
    sa.Column('running_days', sa.JSON(), nullable=False),
    sa.Column('long_run_day', sa.String(), nullable=False),
    sa.Column('speed_workout_days', sa.JSON(), nullable=False),
    sa.Column('automatic_speed_workouts', sa.Boolean(), nullable=False),
    sa.Column('non_long_run_limit', sa.Double(), nullable=True),
    sa.Column('race_day', sa.String(), nullable=False),
    sa.Column('goal_minutes_total', sa.Double(), nullable=False),
    sa.CheckConstraint('current_long_run <= starting_mileage AND desired_peak_long_run <= desired_peak_mileage'),
    sa.CheckConstraint('current_long_run > 0 AND desired_peak_long_run >= current_long_run'),
    sa.CheckConstraint('starting_mileage > 0 AND desired_peak_mileage >= starting_mileage'),
    sa.CheckConstraint('weeks >= 4 AND goal_minutes_total > 0'),
    sa.ForeignKeyConstraint(['plan_id'], ['training_plans.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('plan_id')
    )
    op.create_table('adjustment_proposals',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('base_revision', sa.Integer(), nullable=False),
    sa.Column('report_count', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('accepted_revision', sa.Integer(), nullable=True),
    sa.Column('snapshot', sa.JSON(), nullable=False),
    sa.CheckConstraint("(status IN ('pending','rejected') AND accepted_revision IS NULL) OR (status = 'accepted' AND accepted_revision IS NOT NULL AND accepted_revision = base_revision + 1)"),
    sa.CheckConstraint('report_count > 0'),
    sa.ForeignKeyConstraint(['plan_id', 'accepted_revision'], ['plan_revisions.plan_id', 'plan_revisions.revision'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id', 'base_revision'], ['plan_revisions.plan_id', 'plan_revisions.revision'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('plan_id', 'accepted_revision')
    )
    with op.batch_alter_table('adjustment_proposals', schema=None) as batch_op:
        batch_op.create_index('ix_proposals_base', ['plan_id', 'base_revision'], unique=False)

    op.create_table('training_weeks',
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('week', sa.Integer(), nullable=False),
    sa.Column('week_type', sa.String(), nullable=False),
    sa.Column('target_training_miles', sa.Numeric(precision=14, scale=1), nullable=False),
    sa.Column('warnings', sa.JSON(), nullable=False),
    sa.CheckConstraint('week >= 1 AND target_training_miles >= 0'),
    sa.ForeignKeyConstraint(['plan_id', 'revision'], ['plan_revisions.plan_id', 'plan_revisions.revision'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('plan_id', 'revision', 'week')
    )
    op.create_table('check_ins',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('week', sa.Integer(), nullable=False),
    sa.Column('planned_mileage', sa.Double(), nullable=False),
    sa.Column('actual_mileage', sa.Double(), nullable=False),
    sa.Column('planned_long_run', sa.Double(), nullable=True),
    sa.Column('actual_long_run', sa.Double(), nullable=True),
    sa.Column('effort', sa.String(), nullable=False),
    sa.Column('fatigue', sa.String(), nullable=False),
    sa.Column('recovery_successful', sa.Boolean(), nullable=False),
    sa.Column('recovery_reduction', sa.Double(), nullable=True),
    sa.Column('health', sa.String(), nullable=False),
    sa.Column('resume_after_review', sa.Boolean(), nullable=False),
    sa.Column('notes', sa.String(), nullable=False),
    sa.CheckConstraint('actual_long_run IS NULL OR actual_long_run BETWEEN 0 AND actual_mileage'),
    sa.CheckConstraint('actual_mileage >= 0 AND planned_mileage >= 0'),
    sa.ForeignKeyConstraint(['plan_id', 'revision', 'week'], ['training_weeks.plan_id', 'training_weeks.revision', 'training_weeks.week'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('plan_id', 'id'),
    sa.UniqueConstraint('plan_id', 'week')
    )
    op.create_table('daily_workouts',
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('week', sa.Integer(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('training_miles', sa.Numeric(precision=14, scale=1), nullable=False),
    sa.Column('race_miles', sa.Numeric(precision=14, scale=1), nullable=False),
    sa.Column('warmup', sa.Numeric(precision=14, scale=1), nullable=False),
    sa.Column('quality', sa.Numeric(precision=14, scale=1), nullable=False),
    sa.Column('cooldown', sa.Numeric(precision=14, scale=1), nullable=False),
    sa.Column('pace', sa.String(), nullable=True),
    sa.Column('details', sa.String(), nullable=False),
    sa.Column('recent_completed_max', sa.Double(), nullable=True),
    sa.Column('recent_forecast_max', sa.Numeric(precision=14, scale=1), nullable=True),
    sa.CheckConstraint('training_miles >= 0 AND race_miles >= 0 AND warmup >= 0 AND quality >= 0 AND cooldown >= 0'),
    sa.ForeignKeyConstraint(['plan_id', 'revision', 'week'], ['training_weeks.plan_id', 'training_weeks.revision', 'training_weeks.week'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('plan_id', 'revision', 'day')
    )
    with op.batch_alter_table('daily_workouts', schema=None) as batch_op:
        batch_op.create_index('ix_workouts_week', ['plan_id', 'revision', 'week'], unique=False)

    op.create_table('completed_sessions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('checkin_id', sa.Uuid(), nullable=True),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('miles', sa.Double(), nullable=False),
    sa.CheckConstraint('miles > 0 AND position >= 0'),
    sa.ForeignKeyConstraint(['plan_id', 'checkin_id'], ['check_ins.plan_id', 'check_ins.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id'], ['training_plans.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('plan_id', 'checkin_id', 'position')
    )
    with op.batch_alter_table('completed_sessions', schema=None) as batch_op:
        batch_op.create_index('ix_sessions_history', ['plan_id', 'day'], unique=False)



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('completed_sessions', schema=None) as batch_op:
        batch_op.drop_index('ix_sessions_history')

    op.drop_table('completed_sessions')
    with op.batch_alter_table('daily_workouts', schema=None) as batch_op:
        batch_op.drop_index('ix_workouts_week')

    op.drop_table('daily_workouts')
    op.drop_table('check_ins')
    op.drop_table('training_weeks')
    with op.batch_alter_table('adjustment_proposals', schema=None) as batch_op:
        batch_op.drop_index('ix_proposals_base')

    op.drop_table('adjustment_proposals')
    op.drop_table('runner_profiles')
    op.drop_table('plan_revisions')
    op.drop_table('training_plans')
