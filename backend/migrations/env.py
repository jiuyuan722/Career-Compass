import os
from alembic import context
from sqlalchemy import create_engine
from app.database import Base, DATA_DIR
config = context.config
url = os.getenv('DATABASE_URL', f"sqlite:///{(DATA_DIR / 'career.db').as_posix()}")
DATA_DIR.mkdir(parents=True, exist_ok=True)
if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with create_engine(url).connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
