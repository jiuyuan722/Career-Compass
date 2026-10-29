from fastapi.testclient import TestClient

from test_main import app, client, register, catalog_admin, inputs


def test_expectations_crud_quota_and_owner_isolation(client):
    register(client)
    created = []
    for index in range(5):
        response = client.post('/api/v1/job-expectations', json={'filters': {'positions': [f'工程师{index}'], 'locations': ['郑州', '北京']}})
        assert response.status_code == 201, response.text
        created.append(response.json())
    assert len(client.get('/api/v1/job-expectations').json()) == 5
    assert client.post('/api/v1/job-expectations', json={'filters': {}}).status_code == 409
    first = created[0]
    updated = client.patch('/api/v1/job-expectations/' + first['id'], json={'revision': first['revision'], 'filters': {'positions': ['Java工程师'], 'locations': ['上海']}})
    assert updated.status_code == 200, updated.text
    assert updated.json()['filters']['locations'] == ['上海']
    assert client.patch('/api/v1/job-expectations/' + first['id'], json={'revision': first['revision'], 'filters': {}}).status_code == 409
    other = TestClient(client.app)
    register(other, 'other-student')
    assert other.get('/api/v1/job-expectations').json() == []
    assert other.patch('/api/v1/job-expectations/' + first['id'], json={'revision': 1, 'filters': {}}).status_code == 404
    assert other.delete('/api/v1/job-expectations/' + first['id']).status_code == 404
    assert client.delete('/api/v1/job-expectations/' + first['id']).status_code == 204
    assert client.post('/api/v1/job-expectations', json={'filters': {}}).status_code == 201
    client.post('/api/v1/auth/logout')
    client.post('/api/v1/auth/login', json={'username': 'student@example.com', 'password': 'test-password-123'})
    assert len(client.get('/api/v1/job-expectations').json()) == 5


def test_multi_choice_expectation_search_keyword_and_ranked_snapshot(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    base = dict(company='软件企业', category='full_time', description='SQL', education='本科', salary='6000-9000', industry='信息技术', job_function='开发', major='【本科】计算机科学与技术,【硕士】软件工程', source_url='https://careers.example.com/jobs', status='published')
    for patch in [
        {'title': 'Java工程师', 'location': '郑州'},
        {'title': 'Python工程师', 'location': '北京'},
        {'title': 'Java工程师', 'location': '上海'},
        {'title': '设计师', 'location': '郑州'},
        {'title': 'Java工程师', 'location': '郑州', 'salary': '面议'},
    ]:
        assert admin.post('/api/v1/admin/jobs', json={**base, **patch}).status_code == 201
    filters = dict(locations=['郑州', '北京'], positions=['Java', 'Python'], categories=['full_time', 'internship'], industries=['信息技术'], job_functions=['开发'], majors=['软件工程'], education='本科', min_salary=6000)
    saved = client.post('/api/v1/job-expectations', json={'filters': filters}).json()
    response = client.get('/api/v1/shared-jobs', params={'expectation_id': saved['id']})
    assert response.status_code == 200, response.text
    assert {job['title'] for job in response.json()} == {'Java工程师', 'Python工程师'}
    assert len(client.get('/api/v1/shared-jobs', params={'expectation_id': saved['id'], 'keyword': 'java'}).json()) == 1
    direct = client.get('/api/v1/shared-jobs', params=[('locations', '郑州'), ('locations', '北京'), ('positions', 'Python')])
    assert direct.status_code == 200, direct.text
    assert [job['title'] for job in direct.json()] == ['Python工程师']
    assert client.get('/api/v1/shared-jobs', params={'expectation_id': saved['id'], 'location': '北京'}).status_code == 422
    _, version, _ = inputs(client)
    ranked = client.post('/api/v1/recommendations', json={'expectation_id': saved['id'], 'resume_version_id': version['id'], 'keyword': 'java'})
    assert ranked.status_code == 201, ranked.text
    snapshot = ranked.json()
    assert len(snapshot['jobs']) == 1 and snapshot['jobs'][0]['priority_score'] == 100
    assert snapshot['criteria']['locations'] == ['郑州', '北京']
    assert client.delete('/api/v1/job-expectations/' + saved['id']).status_code == 204
    assert client.get('/api/v1/recommendations/' + snapshot['id']).json() == snapshot
    assert client.get('/api/v1/shared-jobs', params={'expectation_id': saved['id']}).status_code == 404


def test_source_job_can_be_added_once_as_target_and_snapshot_survives_deactivation(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    source = admin.post('/api/v1/admin/jobs', json=dict(title='Java工程师', company='真实来源测试', location='郑州', category='full_time', description='SQL；Java 开发', source_url='https://careers.example.com/java', status='published')).json()
    endpoint = '/api/v1/shared-jobs/' + source['id'] + '/target'
    first = client.post(endpoint)
    assert first.status_code == 201, first.text
    target = first.json()
    assert target['source_shared_job_id'] == source['id']
    assert target['source_snapshot']['description'] == 'SQL；Java 开发'
    assert target['source_url'] == source['source_url']
    assert target['status'] == 'needs_confirmation'
    assert client.post(endpoint).json()['id'] == target['id']
    assert len(client.get('/api/v1/jobs').json()) == 1
    _, version, _ = inputs(client)
    assert client.post('/api/v1/matches', json={'job_id': target['id'], 'resume_version_id': version['id']}).status_code == 409
    confirmation = client.patch('/api/v1/jobs/' + target['id'], json={**{key: target[key] for key in ('title', 'company', 'location', 'description', 'requirements', 'revision')}, 'confirmed': True})
    assert confirmation.status_code == 200, confirmation.text
    assert client.post('/api/v1/matches', json={'job_id': target['id'], 'resume_version_id': version['id']}).status_code == 201
    assert admin.patch('/api/v1/admin/jobs/' + source['id'], json={**source, 'status': 'inactive'}).status_code == 200
    assert next(job for job in client.get('/api/v1/jobs').json() if job['id'] == target['id'])['source_snapshot'] == target['source_snapshot']
    assert client.post(endpoint).status_code == 404
    assert admin.patch('/api/v1/admin/jobs/' + source['id'], json={**source, 'revision': source['revision'] + 1, 'status': 'published'}).status_code == 200
    assert client.delete('/api/v1/jobs/' + target['id']).status_code == 204
    assert client.post(endpoint).status_code == 201
    other = TestClient(client.app)
    register(other, 'other-target-owner')
    assert other.get('/api/v1/jobs').json() == []
    assert other.post(endpoint).status_code == 201


def test_concurrent_creation_cannot_exceed_five_expectations(client):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    register(client)
    for _ in range(4):
        assert client.post('/api/v1/job-expectations', json={'filters': {}}).status_code == 201
    barrier = Barrier(6)
    def create(_):
        peer = TestClient(client.app)
        peer.cookies.update(client.cookies)
        barrier.wait(timeout=10)
        return peer.post('/api/v1/job-expectations', json={'filters': {'locations': ['郑州']}}).status_code
    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(create, range(6)))
    assert sorted(statuses) == [201, 409, 409, 409, 409, 409]
    assert len(client.get('/api/v1/job-expectations').json()) == 5


def test_concurrent_target_additions_are_idempotent(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    source = admin.post('/api/v1/admin/jobs', json=dict(title='开发', company='企业', location='郑州', category='full_time', description='SQL', source_url='https://careers.example.com/concurrent', status='published')).json()
    barrier = Barrier(6)
    def add(_):
        peer = TestClient(client.app)
        peer.cookies.update(client.cookies)
        barrier.wait(timeout=10)
        response = peer.post('/api/v1/shared-jobs/' + source['id'] + '/target')
        assert response.status_code in (200, 201), response.text
        return response.json()['id']
    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = list(pool.map(add, range(6)))
    assert len(set(ids)) == 1
    assert len(client.get('/api/v1/jobs').json()) == 1


def test_options_are_source_based_normalized_and_scoped_to_visible_jobs(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    base = dict(title='开发', company='企业', location='河南省郑州市金水区', category='full_time', description='SQL', major='【本科】软件工程,【硕士】软件工程,【本科】计算机科学与技术', industry='信息技术', job_function='软件开发', source_url='https://careers.example.com/options', status='published')
    assert admin.post('/api/v1/admin/jobs', json=base).status_code == 201
    assert admin.post('/api/v1/admin/jobs', json={**base, 'status': 'needs_review', 'major': '不应显示'}).status_code == 201
    response = client.get('/api/v1/shared-jobs/options')
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['locations'] == [{'value': '郑州', 'count': 1}]
    assert {item['value']: item['count'] for item in data['majors']} == {'软件工程': 1, '计算机科学与技术': 1}
    assert data['job_functions'] == [{'value': '软件开发', 'count': 1}]
    assert admin.post('/api/v1/admin/jobs', json={**base, 'location': '上海'}).status_code == 201
    assert {item['value']: item['count'] for item in client.get('/api/v1/shared-jobs/options').json()['locations']} == {'郑州': 1, '上海': 1}
    assert admin.get('/api/v1/job-expectations').status_code == 403
    assert admin.post('/api/v1/shared-jobs/' + '00000000-0000-0000-0000-000000000000' + '/target').status_code == 403
    other = TestClient(client.app)
    register(other, 'foreign-expectation-reader')
    saved = client.post('/api/v1/job-expectations', json={'filters': {}}).json()
    assert other.get('/api/v1/shared-jobs', params={'expectation_id': saved['id']}).status_code == 404
    assert client.delete('/api/v1/auth/account').status_code == 204
    register(client)
    assert client.get('/api/v1/job-expectations').json() == []


def test_unverified_jd_target_requires_correction_before_confirmation(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    source = admin.post('/api/v1/admin/jobs', json=dict(title='原文缺失岗位', company='企业', location='郑州', category='full_time', description=' ', source_url='https://careers.example.com/missing', status='published')).json()
    response = client.post('/api/v1/shared-jobs/' + source['id'] + '/target')
    assert response.status_code == 201, response.text
    target = response.json()
    assert target['requirements'] == [] and target['description_warning']
    assert target['description'] == source['description']
    body = {key: target[key] for key in ('title', 'company', 'location', 'description', 'revision')}
    assert client.patch('/api/v1/jobs/' + target['id'], json={**body, 'confirmed': True}).status_code in (409, 422)
    updated = client.patch('/api/v1/jobs/' + target['id'], json={**body, 'description': 'SQL', 'confirmed': True})
    assert updated.status_code == 200, updated.text
    assert updated.json()['status'] == 'confirmed' and not updated.json()['description_warning']
    assert updated.json()['source_snapshot'] == target['source_snapshot']

