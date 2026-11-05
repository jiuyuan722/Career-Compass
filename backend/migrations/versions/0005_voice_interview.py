"""Persistent voice connection tickets and recoverable checkpoints."""
from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('voice_sessions',
        sa.Column('interview_id', sa.String(36), sa.ForeignKey('resources.id'), primary_key=True),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('ticket_hash', sa.String(64), nullable=True),
        sa.Column('ticket_expires', sa.Float(), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False))
    op.create_index('ix_voice_sessions_owner_id', 'voice_sessions', ['owner_id'])
    op.create_table('voice_submissions',
        sa.Column('interview_id', sa.String(36), sa.ForeignKey('resources.id'), primary_key=True),
        sa.Column('submission_id', sa.String(80), primary_key=True),
        sa.Column('question_index', sa.Integer(), nullable=False),
        sa.Column('turn_id', sa.String(36), nullable=False),
        sa.UniqueConstraint('interview_id', 'question_index', name='uq_voice_answer_question'))


def downgrade():
    op.drop_table('voice_submissions')
    op.drop_table('voice_sessions')
