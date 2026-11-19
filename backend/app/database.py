"""Persistent resources for SQLite development and PostgreSQL deployment."""
import os
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, String, UniqueConstraint, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

DATA_DIR = Path(os.getenv('DATA_DIR', str(Path(__file__).resolve().parents[1] / 'data')))
def now():
    return datetime.now(timezone.utc).isoformat()
class Base(DeclarativeBase):
    pass
class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(256))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[str | None] = mapped_column(String(40), default=now, nullable=True)
    last_login_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    personal_info: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    avatar: Mapped[str | None] = mapped_column(String(200000), nullable=True)
class LoginSession(Base):
    __tablename__ = 'login_sessions'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    expires_at: Mapped[str] = mapped_column(String(40))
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
class Resource(Base):
    __tablename__ = 'resources'
    __table_args__ = (UniqueConstraint('owner_id', 'kind', 'source_key', name='uq_personal_source'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    source_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    parent_id: Mapped[str | None] = mapped_column(String(36), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    payload: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {'version_id_col': revision}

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

class VoiceSession(Base):
    __tablename__ = 'voice_sessions'
    interview_id: Mapped[str] = mapped_column(ForeignKey('resources.id'), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    ticket_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ticket_expires: Mapped[float]
    payload: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {'version_id_col': revision}

class VoiceSubmission(Base):
    __tablename__ = 'voice_submissions'
    __table_args__ = (UniqueConstraint('interview_id', 'question_index', name='uq_voice_answer_question'),)
    interview_id: Mapped[str] = mapped_column(ForeignKey('resources.id'), primary_key=True)
    submission_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    question_index: Mapped[int]
    turn_id: Mapped[str] = mapped_column(String(36))

class InterviewQuestion(Base):
    __tablename__ = 'interview_questions'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)
    payload: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {'version_id_col': revision}


class AdminAudit(Base):
    __tablename__ = 'admin_audits'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    actor_id: Mapped[str] = mapped_column(String(36), index=True)
    actor_name: Mapped[str] = mapped_column(String(254))
    created_at: Mapped[str] = mapped_column(String(40), default=now, index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    target_id: Mapped[str] = mapped_column(String(36), index=True)
    payload: Mapped[dict] = mapped_column(JSON)


class QuestionCatalogueLock(Base):
    __tablename__ = 'question_catalogue_lock'
    id: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[int] = mapped_column(default=0)


class QuestionImport(Base):
    __tablename__ = 'question_imports'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    actor_id: Mapped[str] = mapped_column(String(36), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(30), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)
    payload: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {'version_id_col': revision}


class MatchingArtifact(Base):
    __tablename__ = 'matching_artifacts'
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    payload: Mapped[dict] = mapped_column(JSON)

def database(url=None):
    from . import job_summaries  # Register ingestion invalidation for CLI imports too.
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    url = url or os.getenv('DATABASE_URL', f"sqlite:///{(DATA_DIR / 'career.db').as_posix()}")
    engine = create_engine(url, connect_args={'check_same_thread': False} if url.startswith('sqlite') else {})
    return engine, sessionmaker(engine, expire_on_commit=False)
