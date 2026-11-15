"""Admin accounts, audit log and durable question imports."""
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('users', sa.Column('must_change_password', sa.Boolean(), nullable=False, server_default=sa.false()))
    # Historical registration timestamps are unknown, not the migration time.
    op.add_column('users', sa.Column('created_at', sa.String(40), nullable=True))
    op.add_column('users', sa.Column('last_login_at', sa.String(40), nullable=True))
    op.create_table('admin_audits',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('actor_id', sa.String(36), nullable=False),
        sa.Column('actor_name', sa.String(254), nullable=False),
        sa.Column('created_at', sa.String(40), nullable=False),
        sa.Column('action', sa.String(80), nullable=False),
        sa.Column('target_id', sa.String(36), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False))
    for name in ('actor_id', 'created_at', 'action', 'target_id'):
        op.create_index('ix_admin_audits_' + name, 'admin_audits', [name])
    op.create_table('question_imports',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('actor_id', sa.String(36), nullable=False),
        sa.Column('filename', sa.String(255), nullable=False),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('created_at', sa.String(40), nullable=False),
        sa.Column('updated_at', sa.String(40), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False))
    for name in ('actor_id', 'status'):
        op.create_index('ix_question_imports_' + name, 'question_imports', [name])
    op.create_table('question_catalogue_lock',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('value', sa.Integer(), nullable=False))
    op.execute(sa.text('INSERT INTO question_catalogue_lock (id,value) VALUES (1,0)'))


def downgrade():
    op.drop_table('question_catalogue_lock')
    op.drop_table('question_imports')
    op.drop_table('admin_audits')
    with op.batch_alter_table('users') as batch:
        for name in ('last_login_at', 'created_at', 'must_change_password', 'enabled'):
            batch.drop_column(name)
