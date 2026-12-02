import asyncio
import pytest
from app.modules.jobs import summaries
from app.database import Base, SharedJob, database


@pytest.fixture
def store(tmp_path):
    engine, sessions = database('sqlite:///' + str(tmp_path / 'summaries.db'))
    Base.metadata.create_all(engine)
    with sessions.begin() as session:
        session.add(SharedJob(id='job', source_key='test', payload={'description': '岗位职责：开发系统。任职要求：熟悉Java。', 'description_quality': 'plain'}))
    yield sessions
    engine.dispose()


def answer(jobs):
    return {key: {'duties': [{'text': '开发系统', 'source': '开发系统'}], 'qualifications': [{'text': '熟悉Java', 'source': '熟悉Java'}]} for key in jobs}


def test_ingestion_update_and_cached_read(store, monkeypatch):
    monkeypatch.setattr(summaries, 'generate', answer)
    assert summaries.process(store)['ready'] == 1
    assert summaries.process(store)['ready'] == 0
    with store.begin() as session:
        row = session.get(SharedJob, 'job')
        row.payload = {**row.payload, 'company': '修改公司'}
    with store() as session:
        assert session.get(SharedJob, 'job').payload['card_summary']['status'] == 'ready'
    with store.begin() as session:
        row = session.get(SharedJob, 'job')
        row.payload = {**row.payload, 'description': '新的职责'}
    with store() as session:
        state = session.get(SharedJob, 'job').payload['card_summary']
        assert state['status'] == 'pending'
        assert not state['duties']


def test_failure_and_explicit_retry(store, monkeypatch):
    def fail(_):
        raise ValueError('无效依据')
    monkeypatch.setattr(summaries, 'generate', fail)
    monkeypatch.setattr(summaries.time, 'sleep', lambda _: None)
    assert summaries.process(store)['failed'] == 1
    assert summaries.process(store)['failed'] == 0
    monkeypatch.setattr(summaries, 'generate', answer)
    assert summaries.process(store, retry_failed=True)['ready'] == 1


def test_concurrent_jd_change_does_not_save_old_result(store, monkeypatch):
    def change(jobs):
        with store.begin() as session:
            row = session.get(SharedJob, 'job')
            row.payload = {**row.payload, 'description': '更新后的JD'}
        return answer(jobs)
    monkeypatch.setattr(summaries, 'generate', change)
    assert summaries.process(store)['stale'] == 1


def test_quota_stops_additional_batches(store, monkeypatch):
    from app.integrations import llm
    with store.begin() as session:
        for i in range(20):
            session.add(SharedJob(id=f'job-{i}', source_key=f'test-{i}', payload={'description': f'开发系统{i}'}))
    calls = []
    def quota(jobs):
        calls.append(jobs)
        raise llm.ModelError('quota', '额度不足')
    monkeypatch.setattr(summaries, 'generate', quota)
    result = summaries.process(store, concurrency=1)
    assert len(calls) == 1
    assert result['failed'] == 10


def test_disabled_worker_never_calls_paid_api(monkeypatch):
    monkeypatch.setenv('JOB_SUMMARIES_ENABLED', 'false')
    monkeypatch.setattr(summaries.llm, 'public_config', lambda: pytest.fail('disabled worker must not inspect or call model'))
    async def stop(_):
        raise asyncio.CancelledError
    monkeypatch.setattr(summaries.asyncio, 'sleep', stop)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(summaries.worker(None))


def test_missing_jd_and_untrusted_quotes(monkeypatch):
    assert summaries.prepare({'description': ''})['card_summary']['status'] == 'unavailable'
    monkeypatch.setattr(summaries.llm, 'generate', lambda *_: summaries.Batch(summaries=[summaries.Summary(key='a', duties=[], qualifications=[summaries.Point(text='熟悉Java', source='凭空添加')])]))
    with pytest.raises(ValueError, match='原文'):
        summaries.generate({'a': {'description': '熟悉Java'}})
    monkeypatch.setattr(summaries.llm, 'generate', lambda *_: summaries.Batch(summaries=[summaries.Summary(key='a', duties=[], qualifications=[summaries.Point(text='熟悉Java', source='熟悉Java')])]))
    assert summaries.generate({'a': {'description': '熟悉Java'}})['a']['duties'] == []
    points = [{'text': '开发系统', 'source': '开发系统'}] * 3
    assert len(summaries.Summary(key='a', duties=points, qualifications=[]).duties) == 2


def test_public_api_returns_stored_summary_without_model(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import create_app
    monkeypatch.setenv('AUTO_CREATE_SCHEMA', 'true')
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    monkeypatch.delenv('JOB_CATALOGUE_NAME', raising=False)
    app = create_app('sqlite:///' + str(tmp_path / 'api.db'), tmp_path / 'files')
    with TestClient(app) as client:
        with app.state.sessions.begin() as session:
            data = summaries.prepare({'title': '开发', 'description': '开发系统', 'description_quality': 'plain', 'active': True, 'status': 'published'})
            data['card_summary'] = {**data['card_summary'], 'status': 'ready', **answer({'one': data})['one']}
            session.add(SharedJob(id='public-summary', source_key='summary', payload=data))
        monkeypatch.setattr(summaries, 'generate', lambda *_: pytest.fail('browsing must not call AI'))
        response = client.get('/api/v1/public/jobs')
        assert response.status_code == 200
        assert response.json()['items'][0]['card_summary']['duties'][0]['text'] == '开发系统'
