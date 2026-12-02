"""Stable database import facade for migrations and existing integrations."""
from .core.database import Base, DATA_DIR, database, now
from app.modules.users.models import User
from app.modules.auth.models import LoginSession
from app.modules.jobs.models import SharedJob, JobSyncRun, JobExpectation
from app.modules.interviews.models import VoiceSession, VoiceSubmission, InterviewQuestion, QuestionCatalogueLock
from app.modules.administration.models import AdminAudit, QuestionImport
from app.modules.matching.models import MatchingArtifact
from app.common.models import Resource

__all__ = [
    'Base', 'DATA_DIR', 'database', 'now', 'Resource', 'User', 'LoginSession',
    'SharedJob', 'JobSyncRun', 'JobExpectation', 'VoiceSession', 'VoiceSubmission',
    'InterviewQuestion', 'QuestionCatalogueLock', 'AdminAudit', 'QuestionImport',
    'MatchingArtifact',
]
