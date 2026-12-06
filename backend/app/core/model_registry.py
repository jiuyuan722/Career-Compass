"""Explicit model registration for metadata and Alembic."""
from app.common.models import Resource
from app.modules.administration.models import AdminAudit, QuestionImport
from app.modules.auth.models import LoginSession
from app.modules.interviews.models import (
    InterviewMemory,
    InterviewQuestion,
    QuestionCatalogueLock,
    VoiceSession,
    VoiceSubmission,
)
from app.modules.jobs.models import JobExpectation, JobSyncRun, SharedJob
from app.modules.matching.models import MatchingArtifact
from app.modules.users.models import User

__all__ = [
    'Resource', 'User', 'LoginSession', 'SharedJob', 'JobSyncRun', 'JobExpectation',
    'VoiceSession', 'VoiceSubmission', 'InterviewQuestion', 'QuestionCatalogueLock', 'InterviewMemory',
    'AdminAudit', 'QuestionImport', 'MatchingArtifact',
]
