import pytest

from test_main import client, app, register, catalog_admin, inputs


def test_job_search_applies_only_selected_filters_without_a_resume(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    base = dict(company='示例企业', category='full_time', description='开发企业应用',
                source_url='https://careers.example.com/job', status='published')
    for extra in [
        {'title': 'Java工程师', 'location': '郑州'},
        {'title': 'Java工程师', 'location': '北京'},
        {'title': 'Python工程师', 'location': '郑州'},
        {'title': 'Java工程师', 'location': '郑州', 'status': 'needs_review'},
    ]:
        assert admin.post('/api/v1/admin/jobs', json={**base, **extra}).status_code == 201
    assert client.get('/api/v1/resumes').json() == []
    response = client.get('/api/v1/shared-jobs', params={'location': '郑州', 'keyword': 'java工程师'})
    assert response.status_code == 200, response.text
    jobs = response.json()
    assert [(job['title'], job['location']) for job in jobs] == [('Java工程师', '郑州')]
    assert jobs[0]['education'] == '' and jobs[0]['salary'] == ''
    assert len(client.get('/api/v1/shared-jobs').json()) == 3
    assert len(client.get('/api/v1/shared-jobs', params={'location': '郑州'}).json()) == 2
    assert client.get('/api/v1/shared-jobs', params={'location': '郑州', 'keyword': 'java工程师', 'education': '本科'}).json() == []
    assert client.get('/api/v1/shared-jobs', params={'min_salary': -1}).status_code == 422
    assert client.get('/api/v1/recommendations').json() == []


def test_partial_filters_keep_jobs_with_unselected_missing_fields_in_resume_ranking(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    _, version, _ = inputs(client)
    job = admin.post('/api/v1/admin/jobs', json=dict(
        title='Java工程师', company='示例企业', location='郑州', category='internship',
        description='SQL', source_url='https://careers.example.com/java', status='published',
    )).json()
    result = client.post('/api/v1/recommendations', json=dict(
        resume_version_id=version['id'], location='郑州', keyword='java工程师',
    ))
    assert result.status_code == 201, result.text
    data = result.json()
    assert [item['job']['id'] for item in data['jobs']] == [job['id']]
    assert data['jobs'][0]['priority_score'] == 100
    assert data['criteria']['education'] == '' and data['criteria']['min_salary'] == 0
    assert client.get('/api/v1/recommendations/' + data['id']).json() == data


def test_hard_filters_run_before_resume_evidence_ranking(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    _, version, _ = inputs(client)
    base = dict(company='测试单位', location='河南省郑州市', category='full_time',
                salary='6000-9000', education='本科及以上', major='',
                source_url='https://careers.example.com/job', status='published')
    for title, changes in [
        ('SQL 分析岗', {'description': 'SQL'}),
        ('研究岗', {'description': 'SQL；用户访谈'}),
        ('异地高分岗', {'description': 'SQL', 'location': '北京'}),
        ('学历不符', {'description': 'SQL', 'education': '硕士及以上'}),
        ('薪资下限不符', {'description': 'SQL', 'salary': '4000-10000'}),
        ('薪资未知', {'description': 'SQL', 'salary': '面议'}),
        ('学历未知', {'description': 'SQL', 'education': ''}),
    ]:
        response = admin.post('/api/v1/admin/jobs', json={**base, 'title': title, **changes})
        assert response.status_code == 201, response.text
    response = client.post('/api/v1/recommendations', json={
        'resume_version_id': version['id'], 'location': '郑州',
        'education': '本科', 'min_salary': 6000,
    })
    assert response.status_code == 201, response.text
    data = response.json()
    assert [item['job']['title'] for item in data['jobs']] == ['SQL 分析岗', '研究岗']
    assert [item['priority_score'] for item in data['jobs']] == [100, 50]
    assert data['criteria']['education'] == '本科'
    assert data['criteria']['min_salary'] == 6000
    assert data['excluded_count'] == 5
    assert client.get('/api/v1/recommendations/' + data['id']).json() == data
    search = client.get('/api/v1/shared-jobs', params={'location': '郑州', 'education': '本科', 'min_salary': 6000})
    assert search.status_code == 200, search.text
    assert {job['id'] for job in search.json()} == {item['job']['id'] for item in data['jobs']}


@pytest.mark.parametrize('salary,education,location,expected', [
    ('6-9K/月', '大专及以上', '郑州市', True),
    ('0.6-1万/月', '学历不限', '郑州', True),
    ('6000', '本科', '河南省郑州市金水区', True),
    ('5000-9000', '本科', '郑州', False),
    ('6000元/天', '本科', '郑州', False),
    ('6-9万/年', '本科', '郑州', False),
    ('6000以下', '本科', '郑州', False),
    ('6000-9000', '', '郑州', False),
    ('6000-9000', '博士', '郑州', False),
    ('6000-9000', '本科', '郑州路', False),
    ('6000-9000', '本科', '新郑州市', False),
])
def test_explicit_job_constraints_handle_units_unknowns_and_city_boundaries(client, monkeypatch, salary, education, location, expected):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    _, version, _ = inputs(client)
    created = admin.post('/api/v1/admin/jobs', json=dict(
        title='分析岗', company='示例企业', location=location, salary=salary,
        education=education, category='full_time', description='SQL',
        source_url='https://careers.example.com/job', status='published',
    ))
    assert created.status_code == 201, created.text
    result = client.post('/api/v1/recommendations', json=dict(
        resume_version_id=version['id'], location='郑州', education='本科', min_salary=6000,
    ))
    assert result.status_code == 201, result.text
    assert bool(result.json()['jobs']) is expected


def test_optional_metadata_filters_and_unknown_information(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    _, version, _ = inputs(client)
    base = dict(title='数据分析', company='示例企业', category='internship',
                description='SQL', source_url='https://careers.example.com/job', status='published')
    for extra in ({'industry': '软件和信息技术服务业', 'job_function': '技术', 'major': '计算机'}, {}):
        response = admin.post('/api/v1/admin/jobs', json={**base, **extra})
        assert response.status_code == 201
    response = client.post('/api/v1/recommendations', json=dict(
        resume_version_id=version['id'], keyword='数据', industry='软件', job_function='技术', major='计算机',
    ))
    assert response.status_code == 201, response.text
    assert len(response.json()['jobs']) == 1
    assert response.json()['jobs'][0]['job']['industry'] == '软件和信息技术服务业'
    search = client.get('/api/v1/shared-jobs', params=dict(keyword='数据', industry='软件', job_function='技术', major='计算机'))
    assert [job['id'] for job in search.json()] == [response.json()['jobs'][0]['job']['id']]


def test_browse_prioritizes_visible_duties_and_qualifications_before_pagination(client, monkeypatch):
    from app.database import SharedJob
    from app.modules.jobs.filters import card_content_priority
    monkeypatch.setenv('SHARED_JOBS_ENABLED','true')
    register(client)
    with client.app.state.sessions.begin() as session:
        for index, summary in enumerate([{}, {'status':'ready','duties':[{'text':'开发'}],'qualifications':[]}, {'status':'ready','duties':[{'text':'开发'}],'qualifications':[{'text':'熟悉Java'}]}]):
            session.add(SharedJob(id=str(index), source_key=str(index),updated_at=str(9-index),payload={'title':'开发','status':'published','active':True,'source':'企业官网','card_summary':summary}))
    from sqlalchemy import update
    with client.app.state.sessions.begin() as session:
        for index in range(3):
            row=session.get(SharedJob,str(index))
            summary={'status':'ready','duties':[{'text':'Develop'}] if index>0 else [],'qualifications':[{'text':'Java'}] if index>1 else []}
            session.execute(update(SharedJob).where(SharedJob.id==str(index)).values(payload={**row.payload,'card_summary':summary}))
    assert [j['id'] for j in client.get('/api/v1/shared-jobs').json()] == ['2','1','0']
    assert [j['id'] for j in client.get('/api/v1/public/jobs').json()['items']] == ['2','1','0']
    assert card_content_priority({'card_summary':{'status':'pending','duties':[{'text':'开发'}],'qualifications':[{'text':'Java'}]}})==0
