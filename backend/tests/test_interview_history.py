from copy import deepcopy

import pytest
from app.database import Resource, VoiceSession, VoiceSubmission
from test_main import app, client, inputs, register


def saved_interview(client, status='active'):
    register(client)
    _, version, job = inputs(client)
    created = client.post('/api/v1/interviews', json={
        'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'rules',
    }).json()
    with client.app.state.sessions() as session:
        row = session.get(Resource, created['id'])
        feedback = {'score': 80, 'clarity': 3, 'method': 3, 'result': 3, 'evidence': '分析数据', 'suggestion': '补充结果证据'}
        row.payload = {**row.payload, 'status': status, 'turns': [
            {'id': 'one', 'question': '介绍项目', 'answer': '分析数据', 'feedback': feedback, 'weight': 1},
            {'id': 'two', 'question': '如何验证', 'answer': '验证结果', 'feedback': {**feedback, 'score': 40}, 'weight': 1.5},
            {'id': 'three', 'question': '还有什么', 'answer': '补充回答', 'assessment_status': 'pending', 'feedback': feedback},
        ], 'summary': {'average': 56, 'suggestions': ['已完成复盘']} if status == 'completed' else None}
        session.commit()
        return deepcopy(row.payload)


def test_partial_review_is_read_only_and_only_scores_assessed_answers(client):
    saved = saved_interview(client)
    response = client.get(f"/api/v1/interviews/{saved['id']}/review")
    assert response.status_code == 200
    review = response.json()
    assert review['status'] == 'active'
    assert review['summary']['average'] == 56
    assert review['summary']['suggestions'] == ['补充结果证据']
    assert 'feedback' not in review['turns'][2]
    with client.app.state.sessions() as session:
        assert session.get(Resource, saved['id']).payload == saved


def test_empty_review_does_not_invent_a_score(client):
    saved = saved_interview(client)
    with client.app.state.sessions() as session:
        row = session.get(Resource, saved['id'])
        row.payload = {**row.payload, 'turns': []}
        session.commit()
    assert client.get(f"/api/v1/interviews/{saved['id']}/review").json()['summary']['average'] is None


@pytest.mark.parametrize('status', ['active', 'completed'])
def test_delete_history_cleans_voice_data_and_preserves_other_records(client, status, monkeypatch):
    # This fixture contains synthetic pending turns, not a running interview.
    # Keep background assessment from racing the history deletion under test.
    monkeypatch.setattr('app.modules.interviews.voice.Coordinator.candidates', lambda self: [])
    saved = saved_interview(client, status)
    root = f"/api/v1/interviews/{saved['id']}"
    assert client.get(root + '/review').json()['status'] == status
    with client.app.state.sessions() as session:
        row = session.get(Resource, saved['id'])
        session.add(VoiceSession(interview_id=row.id, owner_id=row.owner_id, ticket_expires=0, payload={}))
        session.add(VoiceSubmission(interview_id=row.id, submission_id='submitted', question_index=0, turn_id='turn'))
        session.commit()
    assert client.delete(root).status_code == 204
    assert client.get(root).status_code == 404
    assert client.get(root + '/review').status_code == 404
    assert client.get('/api/v1/interviews').json() == []
    assert len(client.get('/api/v1/resumes').json()) == 1
    assert len(client.get('/api/v1/jobs').json()) == 1
    with client.app.state.sessions() as session:
        assert session.get(VoiceSession, saved['id']) is None
        assert session.query(VoiceSubmission).count() == 0


def test_review_and_delete_require_ownership(client):
    saved = saved_interview(client)
    root = f"/api/v1/interviews/{saved['id']}"
    client.post('/api/v1/auth/logout')
    assert client.get(root + '/review').status_code == 401
    assert client.delete(root).status_code == 401
    register(client, 'other-history-user')
    assert client.get(root + '/review').status_code == 404
    assert client.delete(root).status_code == 404
    client.post('/api/v1/auth/logout')
    client.post('/api/v1/auth/login', json={'email': 'student@example.com', 'password': 'test-password-123'})
    assert client.get(root).status_code == 200

@pytest.mark.parametrize('target', ['resume', 'job'])
def test_deleting_resume_or_job_cleans_linked_voice_rows(client, monkeypatch, target):
    from sqlalchemy import event
    # Enforce the same referential constraints as the production PostgreSQL DB.
    @event.listens_for(client.app.state.engine, 'checkout')
    def enforce_foreign_keys(connection, *_):
        connection.execute('PRAGMA foreign_keys=ON')
    monkeypatch.setattr('app.modules.interviews.voice.Coordinator.candidates', lambda self: [])
    saved = saved_interview(client)
    with client.app.state.sessions() as session:
        row = session.get(Resource, saved['id'])
        session.add(VoiceSession(interview_id=row.id, owner_id=row.owner_id, ticket_expires=0, payload={}))
        session.add(VoiceSubmission(interview_id=row.id, submission_id='submitted', question_index=0, turn_id='turn'))
        session.commit()
    resume_id = client.get('/api/v1/resumes').json()[0]['id']
    job_id = client.get('/api/v1/jobs').json()[0]['id']
    path = f'/api/v1/resumes/{resume_id}' if target == 'resume' else f'/api/v1/jobs/{job_id}'
    assert client.delete(path).status_code == 204
    with client.app.state.sessions() as session:
        assert session.get(VoiceSession, saved['id']) is None
        assert session.query(VoiceSubmission).filter_by(interview_id=saved['id']).count() == 0
        assert session.get(Resource, saved['id']) is None
    preserved = '/api/v1/jobs' if target == 'resume' else '/api/v1/resumes'
    assert len(client.get(preserved).json()) == 1
