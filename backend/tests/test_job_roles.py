import pytest
from app.modules.jobs.roles import role_ids
from test_main import app, client, register, catalog_admin, inputs


def test_shared_job_library_is_open_by_default(client, monkeypatch):
    monkeypatch.delenv('SHARED_JOBS_ENABLED', raising=False)
    register(client)
    assert client.get('/api/v1/config').json()['shared_jobs_enabled'] is True


@pytest.mark.parametrize('title,expected', [
    ('Java工程师', True), ('JAVA 开发工程师（校招）', True),
    ('初级Java研发工程师', True), ('JavaScript前端工程师', False),
    ('Java课程销售顾问', False), ('咖啡师', False),
])
def test_java_aliases_do_not_conflate_other_roles(title, expected):
    assert ('role:v1:java' in role_ids({'title': title})) == expected


def test_grouped_roles_filter_aliases_and_preserve_custom_legacy_and_history(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    base = dict(company='软件企业', description='SQL', category='full_time', location='郑州',
                job_function='软件开发', source_url='https://careers.example.com/roles', status='published')
    for patch in [
        {'title': 'Java工程师'}, {'title': 'JAVA 开发工程师（校招）'},
        {'title': 'JavaScript前端工程师'},
        {'title': '研发助理', 'job_function': 'Java开发工程师'},
        {'title': '前端工程师', 'job_function': 'Java开发工程师'},
        {'title': '独有测试岗位'},
        {'title': 'Java工程师', 'status': 'needs_review'},
        {'title': 'Java工程师', 'location': '北京'},
    ]:
        assert admin.post('/api/v1/admin/jobs', json={**base, **patch}).status_code == 201
    options = client.get('/api/v1/shared-jobs/options').json()
    java = next(item for item in options['roles'] if item['value'] == 'role:v1:java')
    assert java['value'] == 'role:v1:java' and java['label'] == 'Java 开发'
    assert java['group'] == '技术研发' and java['count'] == 4
    assert 'Java工程师' in java['aliases']
    assert len(options['roles']) < 100
    saved = client.post('/api/v1/job-expectations', json={'filters': {'positions': ['role:v1:java'], 'locations': ['郑州']}}).json()
    result = client.get('/api/v1/shared-jobs', params={'expectation_id': saved['id']}).json()
    assert {job['title'] for job in result} == {'Java工程师', 'JAVA 开发工程师（校招）', '研发助理'}
    assert all(job['location'] == '郑州' for job in result)
    multi = client.get('/api/v1/shared-jobs', params=[('positions', 'role:v1:java'), ('positions', '独有测试')]).json()
    assert len(multi) == 5
    # Old raw title and exact function constraints retain their original meanings.
    legacy = client.get('/api/v1/shared-jobs', params={'positions': 'Java工程师', 'job_functions': '软件开发'}).json()
    assert len(legacy) == 2
    assert len(client.get('/api/v1/shared-jobs', params={'positions': 'JavaScript'}).json()) == 1
    _, version, _ = inputs(client)
    ranked = client.post('/api/v1/recommendations', json={'expectation_id': saved['id'], 'resume_version_id': version['id']})
    assert ranked.status_code == 201, ranked.text
    snapshot = ranked.json()
    assert snapshot['criteria']['positions'] == ['role:v1:java']
    assert len(snapshot['jobs']) == 3
    client.patch('/api/v1/job-expectations/' + saved['id'], json={'revision': saved['revision'], 'filters': {}})
    assert client.get('/api/v1/recommendations/' + snapshot['id']).json() == snapshot
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'false')
    assert all(item['count'] == 0 for item in client.get('/api/v1/shared-jobs/options').json()['roles'])
