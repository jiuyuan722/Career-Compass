"""Persistent resources for SQLite development and PostgreSQL deployment."""

import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATA_DIR = Path(os.getenv('DATA_DIR', str(Path(__file__).resolve().parents[2] / 'data')))

def now():
    return datetime.now(timezone.utc).isoformat()

class Base(DeclarativeBase):
    pass

def database(url=None):
    """创建引擎与会话工厂，并注册全部实体及岗位摘要监听器。
    返回 (engine, sessions)；事务提交由调用方或请求依赖负责。"""
    from app.modules.jobs import summaries  # noqa: F401 -- register ingestion listeners

    from . import model_registry  # noqa: F401 -- register ORM metadata for CLI entry points
    data_dir = Path(os.getenv('DATA_DIR', str(DATA_DIR)))
    data_dir.mkdir(parents=True, exist_ok=True)
    url = url or os.getenv('DATABASE_URL', f"sqlite:///{(data_dir / 'career.db').as_posix()}")
    engine = create_engine(url, connect_args={'check_same_thread': False} if url.startswith('sqlite') else {})
    return engine, sessionmaker(engine, expire_on_commit=False)
