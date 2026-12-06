"""面试模块：协调规划、提问、回答、评分、语音和复盘。
本模块拥有的 ORM 实体；表名、外键与版本字段须与 Alembic 迁移保持一致。"""
from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, now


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

class QuestionCatalogueLock(Base):
    __tablename__ = 'question_catalogue_lock'
    id: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[int] = mapped_column(default=0)


class InterviewMemory(Base):
    __tablename__ = 'interview_memories'
    __table_args__ = (UniqueConstraint('owner_id', 'job_family', name='uq_interview_memory_owner_family'),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    job_family: Mapped[str] = mapped_column(String(120), index=True)
    weak_indicators: Mapped[dict] = mapped_column(JSON, default=dict)
    recurring_issues: Mapped[list] = mapped_column(JSON, default=list)
    session_count: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)
