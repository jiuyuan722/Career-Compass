"""岗位模块：管理岗位浏览、个人目标、求职期望及摘要。
本模块拥有的 ORM 实体；表名、外键与版本字段须与 Alembic 迁移保持一致。"""
from sqlalchemy import JSON, CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, now


class SharedJob(Base):
    __tablename__ = 'shared_jobs'
    __table_args__ = (UniqueConstraint('source_key', name='uq_shared_jobs_source_key'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_key: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)
    payload: Mapped[dict] = mapped_column(JSON)

class JobSyncRun(Base):
    __tablename__ = 'job_sync_runs'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    initiated_by: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    status: Mapped[str] = mapped_column(String(30), index=True)
    started_at: Mapped[str] = mapped_column(String(40), default=now)
    completed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    result: Mapped[dict] = mapped_column(JSON, default=dict)

class JobExpectation(Base):
    __tablename__ = 'job_expectations'
    __table_args__ = (
        UniqueConstraint('owner_id', 'slot', name='uq_expectation_slot'),
        CheckConstraint('slot >= 1 AND slot <= 5', name='ck_expectation_slot'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    slot: Mapped[int]
    filters: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {'version_id_col': revision}
