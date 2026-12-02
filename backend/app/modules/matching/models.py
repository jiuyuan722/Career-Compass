"""匹配模块：协调检索、证据核验、规则计分和结果复用。
本模块拥有的 ORM 实体；表名、外键与版本字段须与 Alembic 迁移保持一致。"""
from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, now


class MatchingArtifact(Base):
    __tablename__ = 'matching_artifacts'
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    payload: Mapped[dict] = mapped_column(JSON)
