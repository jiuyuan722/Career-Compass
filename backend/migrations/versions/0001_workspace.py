"""Initial persistent workspace schema."""
from alembic import op
import sqlalchemy as sa
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None
def upgrade():
    op.create_table('users', sa.Column('id', sa.String(36), primary_key=True), sa.Column('email', sa.String(254), nullable=False, unique=True), sa.Column('name', sa.String(80), nullable=False), sa.Column('password_hash', sa.String(256), nullable=False))
    op.create_table('login_sessions', sa.Column('token_hash', sa.String(64), primary_key=True), sa.Column('owner_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False), sa.Column('expires_at', sa.String(40), nullable=False))
    op.create_index('ix_login_sessions_owner_id', 'login_sessions', ['owner_id'])
    op.create_table('resources', sa.Column('id', sa.String(36), primary_key=True), sa.Column('owner_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False), sa.Column('kind', sa.String(30), nullable=False), sa.Column('parent_id', sa.String(36)), sa.Column('created_at', sa.String(40), nullable=False), sa.Column('payload', sa.JSON(), nullable=False), sa.Column('revision', sa.Integer(), nullable=False))
    for name in ['owner_id', 'kind', 'parent_id']:
        op.create_index('ix_resources_' + name, 'resources', [name])
def downgrade():
    op.drop_table('resources')
    op.drop_table('login_sessions')
    op.drop_table('users')
