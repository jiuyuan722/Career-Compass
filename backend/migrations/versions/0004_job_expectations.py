"""Owner-scoped job expectations and idempotent source targets."""
from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'job_expectations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('slot', sa.Integer(), nullable=False),
        sa.Column('filters', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.String(40), nullable=False),
        sa.Column('updated_at', sa.String(40), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.UniqueConstraint('owner_id', 'slot', name='uq_expectation_slot'),
        sa.CheckConstraint('slot >= 1 AND slot <= 5', name='ck_expectation_slot'),
    )
    op.create_index('ix_job_expectations_owner_id', 'job_expectations', ['owner_id'])
    with op.batch_alter_table('resources') as batch:
        batch.add_column(sa.Column('source_key', sa.String(200), nullable=True))
        batch.create_unique_constraint('uq_personal_source', ['owner_id', 'kind', 'source_key'])


def downgrade():
    with op.batch_alter_table('resources') as batch:
        batch.drop_constraint('uq_personal_source', type_='unique')
        batch.drop_column('source_key')
    op.drop_table('job_expectations')
