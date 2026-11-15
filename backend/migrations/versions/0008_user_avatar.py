"""Persistent account avatar."""
from alembic import op
import sqlalchemy as sa
revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('users', sa.Column('avatar', sa.String(200000), nullable=True))

def downgrade():
    with op.batch_alter_table('users') as batch:
        batch.drop_column('avatar')
