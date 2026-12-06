"""Cross-session candidate interview memory table."""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'interview_memories',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('job_family', sa.String(120), nullable=False),
        sa.Column('weak_indicators', sa.JSON(), nullable=False),
        sa.Column('recurring_issues', sa.JSON(), nullable=False),
        sa.Column('session_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('updated_at', sa.String(40), nullable=False),
        sa.UniqueConstraint('owner_id', 'job_family', name='uq_interview_memory_owner_family'),
    )
    op.create_index('ix_interview_memories_owner_id', 'interview_memories', ['owner_id'])
    op.create_index('ix_interview_memories_job_family', 'interview_memories', ['job_family'])


def downgrade():
    op.drop_index('ix_interview_memories_job_family', table_name='interview_memories')
    op.drop_index('ix_interview_memories_owner_id', table_name='interview_memories')
    op.drop_table('interview_memories')
