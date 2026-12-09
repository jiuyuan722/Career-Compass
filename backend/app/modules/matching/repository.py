"""匹配模块：协调检索、证据核验、规则计分和结果复用。"""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .models import MatchingArtifact


def cached(session, key):
    """读取持久化匹配工件；未命中返回 None，由业务流程决定是否重新计算。"""
    row = session.get(MatchingArtifact, key)
    return row.payload if row else None


def cached_many(session, keys):
    """批量读取持久化匹配工件，消除 N+1 逐条查库开销。"""
    unique = list(dict.fromkeys(k for k in keys if k))
    if not unique:
        return {}
    rows = session.scalars(select(MatchingArtifact).where(MatchingArtifact.key.in_(unique)))
    return {row.key: row.payload for row in rows}

def store(session, key, kind, payload, owner=None):
    """使用键唯一约束幂等写入工件；并发重复结果不覆盖已有记录，提交由调用方负责。"""
    statement = pg_insert if session.bind.dialect.name == 'postgresql' else sqlite_insert
    session.execute(statement(MatchingArtifact).values(key=key, kind=kind, owner_id=owner, payload=payload).on_conflict_do_nothing(index_elements=['key']))
