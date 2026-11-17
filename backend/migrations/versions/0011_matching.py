"""Versioned matching artifacts and a PostgreSQL vector index."""
from alembic import op
import sqlalchemy as sa
revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('matching_artifacts', sa.Column('key', sa.String(64), primary_key=True), sa.Column('owner_id', sa.String(36), nullable=True), sa.Column('kind', sa.String(30), nullable=False), sa.Column('created_at', sa.String(40), nullable=False), sa.Column('payload', sa.JSON(), nullable=False))
    op.create_index('ix_matching_artifacts_owner_id', 'matching_artifacts', ['owner_id'])
    op.create_index('ix_matching_artifacts_kind', 'matching_artifacts', ['kind'])
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('CREATE TABLE job_vectors (job_id VARCHAR(36) PRIMARY KEY REFERENCES shared_jobs(id) ON DELETE CASCADE, content_hash VARCHAR(64) NOT NULL, model VARCHAR(200) NOT NULL, embedding vector(1024) NOT NULL)')
        op.execute('CREATE INDEX ix_job_vectors_cosine ON job_vectors USING hnsw (embedding vector_cosine_ops)')


def downgrade():
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('DROP TABLE job_vectors')
    op.drop_table('matching_artifacts')
