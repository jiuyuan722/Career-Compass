"""Regression tests for backend code audit fixes."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.core.database import Base, database, now
from app.integrations import llm
from app.modules.administration import service as administration_service
from app.modules.auth import service as auth_service
from app.modules.jobs import filters as job_filters
from app.modules.jobs.models import JobSyncRun, SharedJob
from app.modules.matching import engine as matching_engine
from app.modules.users import service as users_service
from app.modules.users.models import User
from app.modules.users.schemas import ProfileChange


def test_published_days_uses_beijing_date(monkeypatch):
    # 00:30 Beijing time on 2026-12-03 is still 2026-12-02 16:30 UTC.
    beijing_early = datetime(2026, 12, 3, 0, 30, tzinfo=timezone(timedelta(hours=8)))

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return beijing_early.astimezone(tz) if tz else beijing_early.replace(tzinfo=None)

    monkeypatch.setattr(job_filters, 'datetime', FixedDatetime)
    criteria = SimpleNamespace(
        locations=[],
        location='',
        positions=[],
        categories=[],
        category='all',
        industries=[],
        job_functions=[],
        majors=[],
        education='',
        min_salary=0,
        keyword='',
        industry='',
        job_function='',
        major='',
        published_days=3,
    )
    job = {'published_at': '2026-12-03', 'title': '后端工程师', 'company': '测试公司', 'description': 'Python'}
    assert job_filters.meets_constraints(job, criteria) is True


def test_rerank_requires_api_key_before_request(monkeypatch):
    monkeypatch.delenv('MATCH_RERANK_API_KEY', raising=False)
    monkeypatch.delenv('DASHSCOPE_API_KEY', raising=False)
    with pytest.raises(llm.ModelError) as exc_info:
        matching_engine.rerank([{'title': 'Python'}], 'Python')
    assert exc_info.value.code == 'configuration'
    assert exc_info.value.status_code == 503


def test_matching_score_rejects_whitespace_achievement_evidence(monkeypatch):
    job = matching_engine.prepare_job({
        'title': '后端工程师',
        'description': '岗位职责：1. 负责后端服务开发，熟悉 Python 和 PostgreSQL。',
    })
    profile = matching_engine.stored_profile(job)
    resume = {'text': '熟悉 Java 开发', 'name': '测试简历'}
    fake_output = matching_engine.Assessment(
        items=[
            matching_engine.Judgment(
                index=idx,
                status='missing_evidence',
                score=0,
                evidence='',
                explanation='未提及相关能力',
            )
            for idx in range(len(profile.requirements))
        ],
        achievements=[
            matching_engine.Achievement(label='空证据成果', evidence='   ', reason='测试')
        ],
    )
    with pytest.raises(llm.ModelError) as exc_info:
        matching_engine.score(resume, profile, fake_output)
    assert exc_info.value.code == 'invalid_output'


def test_admin_cannot_self_delete_account():
    svc = auth_service.Service(SimpleNamespace())
    admin = User(id='admin-1', email='admin_test', name='管理员', password_hash='salt:hash', is_admin=True)
    with pytest.raises(HTTPException) as exc_info:
        svc.delete_account(admin, MagicMock())
    assert exc_info.value.status_code == 403


def test_update_profile_preserves_avatar_when_omitted():
    svc = users_service.Service(SimpleNamespace(services=SimpleNamespace(auth=auth_service.Service(SimpleNamespace()))))
    user = User(id='u1', email='student_a', name='旧名字', password_hash='salt:hash', avatar='data:image/jpeg;base64,abc')
    session = MagicMock()
    payload = ProfileChange(name='新名字', username='student_a')
    result = svc.update_profile(payload, MagicMock(), user, session)
    assert result['name'] == '新名字'
    assert user.avatar == 'data:image/jpeg;base64,abc'


def test_zzu_sync_preserves_inactive_status_and_blocks_concurrent_runs(tmp_path, monkeypatch):
    engine, sessions = database(f"sqlite:///{(tmp_path / 'sync.db').as_posix()}")
    Base.metadata.create_all(engine)
    try:
        with sessions() as session:
            admin = User(id='admin-1', email='admin_sync', name='管理员', password_hash='salt:hash', is_admin=True)
            session.add(admin)
            session.add(
                SharedJob(
                    id='job-1',
                    source_key='zzu:1',
                    created_at=now(),
                    updated_at=now(),
                    payload={
                        'id': 'job-1',
                        'source_key': 'zzu:1',
                        'title': '测试岗位',
                        'description': '岗位描述',
                        'status': 'inactive',
                        'active': False,
                        'revision': 2,
                    },
                )
            )
            run = JobSyncRun(id='run-1', initiated_by='admin-1', status='queued', started_at=now(), completed_at=None, result={})
            session.add(run)
            session.commit()

            svc = administration_service.Service(SimpleNamespace(sessions=sessions))
            with pytest.raises(HTTPException) as exc_info:
                svc.start_zzu_sync(MagicMock(), 5, admin, session)
            assert exc_info.value.status_code == 409

        monkeypatch.setattr(
            administration_service.zzu,
            'collect',
            lambda limit_per_category: [
                {
                    'source_key': 'zzu:1',
                    'title': '测试岗位',
                    'company': '测试公司',
                    'location': '郑州',
                    'salary': '10k',
                    'category': 'full_time',
                    'description': '新描述',
                    'description_quality': 'plain',
                    'status': 'needs_review',
                    'active': True,
                    'collected_at': now(),
                }
            ],
        )
        monkeypatch.setattr(administration_service.job_matching, 'prepare_job', lambda data, old=None: data)
        svc = administration_service.Service(SimpleNamespace(sessions=sessions))
        svc.sync_zzu('run-1', sessions, 5)
        with sessions() as session:
            row = session.get(SharedJob, 'job-1')
            assert row.payload['status'] == 'inactive'
            assert row.payload['active'] is False
    finally:
        engine.dispose()
