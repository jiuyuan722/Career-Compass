import uuid

import pytest
from fastapi.testclient import TestClient

from app.database import SharedJob
from app.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    monkeypatch.setenv('ZZU_PUBLICATION_ENABLED', 'false')
    app = create_app(f"sqlite:///{(tmp_path / 'public.db').as_posix()}", tmp_path / 'files')
    with TestClient(app) as client:
        yield client


def seed(client, **changes):
    key = str(uuid.uuid4())
    payload = {
        'title': 'Java 工程师', 'company': '公开企业', 'description': '开发 SQL 服务',
        'location': '郑州', 'salary': '8000-12000', 'category': 'full_time',
        'status': 'published', 'active': True, 'source_url': 'https://careers.example.com/jobs/1',
        'admin_edited': True, 'reviewed_by': 'private-admin', 'review_method': 'manual',
        **changes,
    }
    with client.app.state.sessions() as session:
        session.add(SharedJob(id=key, source_key=key, payload=payload))
        session.commit()
    return key


def test_public_catalogue_search_pagination_and_private_boundaries(client):
    for number in range(13):
        seed(client, title=f'Java 工程师 {number}')
    seed(client, title='待审核', status='needs_review')
    seed(client, title='已停用', active=False)
    seed(client, title='学校授权未开启', source_url='https://job.zzu.edu.cn/job/view/id/1')
    result = client.get('/api/v1/public/jobs').json()
    assert result['total'] == 13 and len(result['items']) == 12
    second = client.get('/api/v1/public/jobs?page=2').json()
    assert len(second['items']) == 1
    assert {item['id'] for item in result['items']}.isdisjoint(item['id'] for item in second['items'])
    assert 'reviewed_by' not in result['items'][0]
    assert 'admin_edited' not in result['items'][0]
    assert client.get('/api/v1/public/jobs?keyword=sql').json()['total'] == 13
    assert client.get('/api/v1/public/jobs?keyword=公开企业').json()['total'] == 13
    assert client.get('/api/v1/public/jobs?keyword=不存在').json()['total'] == 0
    assert client.get('/api/v1/public/jobs?page=0').status_code == 422
    assert client.get('/api/v1/public/jobs?keyword=' + 'a' * 201).status_code == 422
    for path in ('resumes', 'jobs', 'reports', 'interviews', 'job-expectations', 'admin/jobs'):
        assert client.get(f'/api/v1/{path}').status_code == 401
    assert client.post('/api/v1/shared-jobs/' + result['items'][0]['id'] + '/target').status_code == 401


def test_public_catalogue_respects_publication_switches(client, monkeypatch):
    seed(client)
    seed(client, source_url='https://job.zzu.edu.cn/job/view/id/1')
    assert client.get('/api/v1/public/jobs').json()['total'] == 1
    monkeypatch.setenv('ZZU_PUBLICATION_ENABLED', 'true')
    assert client.get('/api/v1/public/jobs').json()['total'] == 2
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'false')
    assert client.get('/api/v1/public/jobs').json() == {'items': [], 'total': 0, 'page': 1}
