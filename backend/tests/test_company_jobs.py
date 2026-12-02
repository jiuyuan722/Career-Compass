import httpx
import pytest
from sqlalchemy import select

from app.database import SharedJob
from app.import_company_jobs import archive_zzu, collect, save_job, activate_catalogue, ARCHIVE, COMBINED
from app.modules.matching.engine import stored_profile
from app.sources.company_careers import netease_job, tencent_job
from test_main import app, client, register, catalog_admin


def netease_raw():
    return {'id': 1, 'name': '开发实习生', 'description': '开发Java服务\n编写测试', 'requirement': '本科在读\n熟悉Java优先', 'workType': '1', 'workPlaceNameList': ['北京', '上海'], 'reqEducationName': '本科', 'updateTime': 1794921103000}


def test_source_fields_original_jd_missing_fields_and_structure(client):
    job = netease_job(netease_raw())
    assert job['category'] == 'internship' and job['location'] == '北京、上海'
    assert job['salary'] == '' and job['published_at'] == ''
    assert job['responsibilities_text'] == '开发Java服务\n编写测试'
    with client.app.state.sessions.begin() as session:
        assert save_job(session, job)
    with client.app.state.sessions.begin() as session:
        assert not save_job(session, {**job, 'description': job['description']+'\n了解SQL'})
    with client.app.state.sessions() as session:
        rows = list(session.scalars(select(SharedJob)))
        assert len(rows) == 1
        assert rows[0].payload['database_name'] == COMBINED
        assert rows[0].payload['revision'] == 2
        assert stored_profile(rows[0].payload).requirements
        assert rows[0].payload['raw_source']['requirement'] == netease_raw()['requirement']


def test_tencent_detail_and_empty_login_content_rejected():
    job = tencent_job({'PostId': '123', 'RecruitPostName': 'Java开发', 'Responsibility': '负责Java开发', 'Requirement': '本科及以上学历', 'RequireWorkYearsName': '三年以上工作经验'})
    assert job['source_url'] == 'https://careers.tencent.com/jobdesc.html?postId=123'
    assert job['education'] == '本科及以上学历'
    with pytest.raises(ValueError):
        netease_job({'id': 1, 'name': '请登录'})


def test_collect_pagination_dedup_and_error_records(client, tmp_path):
    def serve(request):
        import json
        page = json.loads(request.content)['currentPage']
        rows = [netease_raw()] if page == 1 else [{**netease_raw(), 'id': 2, 'requirement': ''}]
        return httpx.Response(200, json={'code': 200, 'data': {'list': rows, 'total': 21}})
    with httpx.Client(transport=httpx.MockTransport(serve)) as http:
        report = collect(client.app.state.sessions, http, limit=0, delay=0, selected=['netease'], output=tmp_path/'report.json')
    assert report['status'] == 'completed_with_errors'
    stats = report['sources']['netease']
    assert stats['inserted'] == 1 and stats['processed'] == 2 and stats['pages'] == 2
    assert stats['failed'][0]['source_job_id'] == '2'


def test_project_catalogue_filter_targets_and_preserved_accounts(client, monkeypatch):
    register(client)
    with client.app.state.sessions.begin() as session:
        save_job(session, netease_job(netease_raw()))
        row = session.scalar(select(SharedJob))
        row.payload = {**row.payload, 'status': 'published'}
        session.add(SharedJob(id='legacy', source_key='zzu:legacy', payload={**row.payload, 'database_name': ARCHIVE, 'title': '旧岗位'}))
        job_id = row.id
    monkeypatch.setenv('JOB_CATALOGUE_NAME', COMBINED)
    public = client.get('/api/v1/public/jobs').json()
    assert public['total'] == 1
    assert len(client.get('/api/v1/shared-jobs').json()) == 1
    assert len(client.get('/api/v1/shared-jobs?locations=北京').json()) == 1
    assert client.get('/api/v1/shared-jobs?locations=郑州').json() == []
    assert client.get('/api/v1/shared-jobs/options').status_code == 200
    target = client.post(f'/api/v1/shared-jobs/{job_id}/target')
    assert target.status_code == 201
    assert client.post(f'/api/v1/shared-jobs/{job_id}/target').status_code == 200
    assert target.json()['source_snapshot']['source_url'].startswith('https://hr.163.com/job-detail')
    assert client.get('/api/v1/resumes').status_code == 200


def test_archive_and_activation_keep_original_jobs_and_personal_data(client, tmp_path):
    from app.database import database
    engine, sessions = database(f'sqlite:///{(tmp_path / "catalogue.db").as_posix()}')
    SharedJob.__table__.create(engine)
    with client.app.state.sessions.begin() as session:
        session.add(SharedJob(id='original', source_key='zzu:original', payload={'description': '原始JD', 'status': 'published', 'active': True}))
    assert archive_zzu(client.app.state.sessions, sessions) == 1
    with sessions() as session:
        assert session.get(SharedJob, 'original').payload['description'] == '原始JD'
    # The combined catalogue is separate from the archive.
    with sessions.begin() as session:
        session.delete(session.get(SharedJob, 'original'))
        save_job(session, netease_job(netease_raw()))
    assert activate_catalogue(sessions, client.app.state.sessions) == 1
    assert activate_catalogue(sessions, client.app.state.sessions) == 1
    with client.app.state.sessions() as session:
        rows = list(session.scalars(select(SharedJob)))
        assert len(rows) == 2
        assert session.get(SharedJob, 'original').payload['description'] == '原始JD'
        combined = next(row for row in rows if row.source_key.startswith('netease:'))
        assert combined.payload['status'] == 'published'
        assert combined.payload['id'] == combined.id
    engine.dispose()


def test_admin_new_jobs_join_selected_catalogue(client, monkeypatch):
    monkeypatch.setenv('JOB_CATALOGUE_NAME', COMBINED)
    admin = catalog_admin(client)
    response = admin.post('/api/v1/admin/jobs', json={'title': '开发', 'category': 'full_time', 'description': 'Java开发', 'source_url': 'https://example.com/job/1', 'status': 'published'})
    assert response.status_code == 201
    assert response.json()['database_name'] == COMBINED
    assert client.get('/api/v1/public/jobs').json()['total'] == 1
