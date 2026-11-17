"""Student personal information, separate from login credentials."""
from alembic import op
import sqlalchemy as sa
revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('users', sa.Column('personal_info', sa.JSON(), nullable=True))

def downgrade():
    with op.batch_alter_table('users') as batch:
        batch.drop_column('personal_info')
