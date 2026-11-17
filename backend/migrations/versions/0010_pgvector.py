"""Enable vector retrieval on PostgreSQL; keep SQLite test compatibility."""
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('CREATE EXTENSION IF NOT EXISTS vector')


def downgrade():
    # Extension may serve other tables: downgrading must not drop user vector data.
    pass
