import httpx
import pytest
from sqlalchemy import select

from app.database import SharedJob, Resource
from app.refresh_zzu_jobs import reconcile, inspect_missing, discover
from app.import_company_jobs import ARCHIVE
from test_main import app, client, register
from test_zzu_source import packed_fragment


def test_refresh_preserves_jd_personal_snapshots_and_other_catalogue(client):
    user = register(client)
    with client.app.state.sessions.begin() as s:
        for key in ['zzu:1', 'zzu:2', 'netease:3']:
            s.add(SharedJob(id=key, source_key=key, payload={'id': key, 'title': '原岗位',
                'description': '负责Java开发，熟悉SQL', 'description_quality': 'plain',
                'status': 'published', 'active': True}))
        s.add(Resource(id='target', owner_id=user['id'], kind='job', payload={'source_snapshot': {'source_key': 'zzu:2', 'description': '旧JD'}}))
    current = {'zzu:1': {'source_key': 'zzu:1', 'title': '更新名称', 'description': '',
                        'description_quality': 'missing', 'status': 'needs_review'},
               'zzu:4': {'source_key': 'zzu:4', 'title': '新增', 'description': '负责机械设计',
                        'description_quality': 'plain', 'company': '公司'}}
    stats = reconcile(client.app.state.sessions, current, {'zzu:2': 'http_404'})
    assert stats == {'inserted': 1, 'updated': 1, 'deleted': 1}
    with client.app.state.sessions() as s:
        row = s.get(SharedJob, 'zzu:1').payload
        assert row['description'] == '负责Java开发，熟悉SQL'
        assert row['description_quality'] == 'plain' and row['status'] == 'published'
        assert row['database_name'] == ARCHIVE and row['title'] == '更新名称'
        assert s.get(SharedJob, 'zzu:2') is None
        assert s.get(SharedJob, 'netease:3') is not None
        assert s.get(Resource, 'target').payload['source_snapshot']['description'] == '旧JD'
    assert reconcile(client.app.state.sessions, current, {})['inserted'] == 0


def test_deletion_guard_and_admin_edits(client):
    with client.app.state.sessions.begin() as s:
        s.add(SharedJob(id='one', source_key='zzu:1', payload={'title': '管理员名称', 'description': '管理员JD', 'admin_edited': True, 'status': 'published'}))
    reconcile(client.app.state.sessions, {'zzu:1': {'title': '来源名称', 'description': '来源JD'}}, {})
    with client.app.state.sessions() as s:
        assert s.get(SharedJob, 'one').payload['description'] == '管理员JD'
    with pytest.raises(ValueError):
        reconcile(client.app.state.sessions, {'zzu:1': {}}, {'zzu:1': 'http_404'})
    with pytest.raises(ValueError):
        reconcile(client.app.state.sessions, {}, {'netease:1': 'http_404'})


def test_unlisted_is_not_automatically_deleted_and_login_is_uncertain():
    def serve(request):
        identity = request.url.path.rsplit('/', 1)[-1]
        if identity == '1': return httpx.Response(404)
        if identity == '2': return httpx.Response(200, text=packed_fragment('<p>负责开发Java系统</p>'))
        if identity == '3': return httpx.Response(200, text='请登录')
        return httpx.Response(200, text='数据正在审核中或审核未通过')
    with httpx.Client(transport=httpx.MockTransport(serve)) as http:
        removed, retained, uncertain = inspect_missing(http, [
            {'source_key': f'zzu:{i}', 'source_url': f'https://job.zzu.edu.cn/job/view/id/{i}'} for i in range(1,5)])
    assert set(removed) == {'zzu:1','zzu:4'}
    assert retained == ['zzu:2'] and uncertain[0]['key'] == 'zzu:3'


def test_incomplete_listing_raises_without_reconciliation(monkeypatch):
    def broken(category, client, delay):
        yield [{'source_key': 'zzu:1'}]
        raise ValueError('pagination failed')
    monkeypatch.setattr('app.sources.zzu.listing_pages', broken)
    with pytest.raises(ValueError): discover(None, lambda report: None)


def test_expired_source_notice_is_explicit_unavailability():
    from app.sources.zzu import detail_unavailable
    assert detail_unavailable('<main>信息已过期，无法查看</main>') == 'source_expired'
    assert detail_unavailable('<main>数据不存在或已过期</main>') == 'source_expired'
    assert detail_unavailable('<main>请登录查看</main>') == ''


def test_reappearing_readable_job_recovers_but_admin_hidden_stays_hidden(client):
    with client.app.state.sessions.begin() as s:
        for i in [1,2]:
            s.add(SharedJob(id=str(i), source_key=f'zzu:{i}', payload={'status': 'inactive', 'description': '', 'admin_edited': i==2}))
    reconcile(client.app.state.sessions, {f'zzu:{i}': {'description': '负责Java开发', 'description_quality': 'plain'} for i in [1,2]}, {})
    with client.app.state.sessions() as s:
        assert s.get(SharedJob, '1').payload['status'] == 'published'
        assert s.get(SharedJob, '1').payload['description_quality'] == 'plain'
        assert s.get(SharedJob, '2').payload['status'] == 'inactive'
