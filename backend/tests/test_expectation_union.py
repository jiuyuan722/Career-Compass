from test_main import client, app, register, catalog_admin, inputs
from uuid import uuid4
from fastapi.testclient import TestClient


def test_complete_expectation_groups_are_unioned_before_ranking_and_snapshotting(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    groups = []
    for filters in [dict(positions=['前端'], locations=['北京'], categories=['full_time'], min_salary=10000), dict(positions=['后端'], locations=['上海'], categories=['full_time'], min_salary=15000)]:
        groups.append(client.post('/api/v1/job-expectations', json={'filters': filters}).json())
    jobs = []
    for title, city, salary in [('前端', '北京', '10000-20000'), ('后端', '上海', '15000-20000'), ('后端', '北京', '10000-20000'), ('后端', '上海', '12000-20000')]:
        jobs.append(admin.post('/api/v1/admin/jobs', json=dict(title=title, location=city, salary=salary, company='测试公司', category='full_time', description='SQL', source_url='https://careers.example.com/union', status='published')).json())
    ids = [g['id'] for g in groups]
    browsed = client.get('/api/v1/shared-jobs', params=[('expectation_ids', value) for value in ids])
    assert browsed.status_code == 200, browsed.text
    assert {j['id'] for j in browsed.json()} == {jobs[0]['id'], jobs[1]['id']}
    _, version, _ = inputs(client)
    ranked = client.post('/api/v1/recommendations', json={'expectation_ids': ids, 'resume_version_id': version['id']})
    assert ranked.status_code == 201, ranked.text
    snapshot = ranked.json()
    assert {j['job']['id'] for j in snapshot['jobs']} == {jobs[0]['id'], jobs[1]['id']}
    assert len(snapshot['criteria']['expectation_groups']) == 2
    assert client.delete('/api/v1/job-expectations/' + ids[0]).status_code == 204
    assert client.get('/api/v1/recommendations/' + snapshot['id']).json() == snapshot


def test_completing_all_expectations_is_atomic_conflict_checked_and_retryable(client):
    register(client)
    original = client.post('/api/v1/job-expectations', json={'filters': {'positions': ['前端'], 'locations': ['北京']}}).json()
    request = {'request_id': str(uuid4()), 'base': [{'id': original['id'], 'revision': original['revision']}], 'items': [
        {'id': original['id'], 'filters': {'positions': ['前端'], 'locations': ['上海'], 'min_salary': 10000}},
        {'id': str(uuid4()), 'filters': {'positions': ['后端'], 'locations': ['北京'], 'min_salary': 15000}},
    ]}
    saved = client.put('/api/v1/job-expectations', json=request)
    assert saved.status_code == 200, saved.text
    assert len(saved.json()) == 2
    assert saved.json()[0]['filters']['locations'] == ['上海']
    assert client.put('/api/v1/job-expectations', json=request).json() == saved.json()
    stale = {**request, 'request_id': str(uuid4()), 'items': []}
    assert client.put('/api/v1/job-expectations', json=stale).status_code == 409
    assert client.get('/api/v1/job-expectations').json() == saved.json()
    assert client.put('/api/v1/job-expectations', json={**request, 'request_id': str(uuid4()), 'items': request['items'] * 3}).status_code == 422


def test_union_deduplicates_jobs_applies_keywords_and_preserves_account_isolation(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    base = dict(company='合并测试', location='郑州', category='full_time', description='SQL', source_url='https://careers.example.com/deduplicate', status='published')
    matching = admin.post('/api/v1/admin/jobs', json={**base, 'title': 'Java工程师'}).json()
    admin.post('/api/v1/admin/jobs', json={**base, 'title': 'Python工程师'})
    ids = [client.post('/api/v1/job-expectations', json={'filters': filters}).json()['id'] for filters in [{'locations': ['郑州']}, {'positions': ['Java']}]]
    assert len(client.get('/api/v1/shared-jobs', params=[('expectation_ids', value) for value in ids]).json()) == 2
    query = [('expectation_ids', value) for value in ids] + [('keyword', 'Java')]
    assert [item['id'] for item in client.get('/api/v1/shared-jobs', params=query).json()] == [matching['id']]
    assert client.get('/api/v1/shared-jobs', params=query + [('min_salary', '1000')]).status_code == 422
    other = TestClient(client.app)
    register(other, 'another-union-owner')
    assert other.get('/api/v1/shared-jobs', params=query).status_code == 404
    assert other.put('/api/v1/job-expectations', json={'request_id': str(uuid4()), 'base': [], 'items': [{'id': ids[0], 'filters': {}}]}).status_code == 404
