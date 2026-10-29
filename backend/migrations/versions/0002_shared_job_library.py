"""Shared, reviewable job catalogue and import runs."""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'shared_jobs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('source_key', sa.String(200), nullable=False),
        sa.Column('created_at', sa.String(40), nullable=False),
        sa.Column('updated_at', sa.String(40), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.UniqueConstraint('source_key', name='uq_shared_jobs_source_key'),
    )
    op.create_table(
        'job_sync_runs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('initiated_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('started_at', sa.String(40), nullable=False),
        sa.Column('completed_at', sa.String(40), nullable=True),
        sa.Column('result', sa.JSON(), nullable=False),
    )
    op.create_index('ix_job_sync_runs_initiated_by', 'job_sync_runs', ['initiated_by'])
    op.create_index('ix_job_sync_runs_status', 'job_sync_runs', ['status'])


def downgrade():
    op.drop_table('job_sync_runs')
    op.drop_table('shared_jobs')
