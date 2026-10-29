import httpx

from app.database import Base, SharedJob, database
from app.import_jobs import run_import
from sqlalchemy import select
from test_zzu_source import packed_fragment


def test_one_shot_import_approves_every_page_and_resumes_without_duplicate_details(tmp_path):
    engine, sessions = database(f"sqlite:///{(tmp_path / 'import.db').as_posix()}")
    Base.metadata.create_all(engine)
    requested = []
    def handler(request):
        path = request.url.path
        requested.append(path)
        if '/job/view/' in path:
            return httpx.Response(200, text=packed_fragment('<p>岗位职责：SQL</p>'))
        job_id = 2 if '/d_category/1' in path else 1
        return httpx.Response(200, text=packed_fragment(f'<li data-id="{job_id}"><a href="/job/view/id/{job_id}">分析岗位</a></li>'))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        first = run_import(sessions, client, delay=0)
        second = run_import(sessions, client, delay=0)
    assert first['status'] == second['status'] == 'completed'
    assert first['discovered'] == first['details_complete'] == 2
    assert requested.count('/job/view/id/1') == 1
    with sessions() as session:
        jobs = list(session.scalars(select(SharedJob)))
        assert len(jobs) == 2
        assert all(j.payload['status'] == 'published' and j.payload['description'] == '岗位职责：SQL' for j in jobs)
        assert all(j.payload['review_method'] == 'initial_batch_default' for j in jobs)
    engine.dispose()


def test_default_approval_does_not_rank_unreadable_job_descriptions(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import create_app
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    monkeypatch.setenv('ZZU_PUBLICATION_ENABLED', 'true')
    app = create_app(f"sqlite:///{(tmp_path / 'quality.db').as_posix()}", tmp_path / 'files')
    def handler(request):
        content = '<p>SQL \ue123</p>' if '/job/view/' in request.url.path else '<li data-id="9"><a href="/job/view/id/9">测试岗位</a></li>'
        return httpx.Response(200, text=packed_fragment(content))
    with TestClient(app) as client, httpx.Client(transport=httpx.MockTransport(handler)) as source:
        run_import(app.state.sessions, source, delay=0)
        client.post('/api/v1/auth/register', json={'username': 'job_viewer', 'password': 'viewer-test-123'})
        assert len(client.get('/api/v1/shared-jobs').json()) == 1
        resume = client.post('/api/v1/resumes/text', json={'name': '简历', 'text': 'SQL 项目'}).json()
        version = client.patch('/api/v1/resume-versions/' + resume['versions'][0]['id'], json={'name': '简历', 'text': 'SQL 项目'}).json()
        response = client.post('/api/v1/recommendations', json={'resume_version_id': version['id']})
        assert response.status_code == 201
        assert response.json()['jobs'] == []
        assert response.json()['excluded_count'] == 1
        monkeypatch.setenv('ZZU_PUBLICATION_ENABLED', 'false')
        assert client.get('/api/v1/shared-jobs').json() == []
        assert client.post('/api/v1/recommendations', json={'resume_version_id': version['id']}).json()['jobs'] == []


def test_source_review_notice_is_recorded_unavailable_without_inventing_a_jd(tmp_path):
    engine, sessions = database(f"sqlite:///{(tmp_path / 'unavailable.db').as_posix()}")
    Base.metadata.create_all(engine)
    def handler(request):
        if '/job/view/' in request.url.path:
            return httpx.Response(200, text='<main>数据正在审核中或审核未通过</main>')
        return httpx.Response(200, text=packed_fragment('<li data-id="9"><a href="/job/view/id/9">原站限制详情的岗位</a></li>'))
    with httpx.Client(transport=httpx.MockTransport(handler)) as source:
        report = run_import(sessions, source, delay=0)
    assert report['status'] == 'completed'
    assert report['unavailable'] == 1
    with sessions() as session:
        job = session.scalar(select(SharedJob)).payload
        assert job['status'] == 'inactive'
        assert job['description'] == ''
        assert job['availability_reason'] == 'source_under_review_or_rejected'
    engine.dispose()
