import pytest
from sqlalchemy import select

from app.modules.matching import engine as m
from app.integrations import llm
from app.backfill_job_requirements import backfill
from app.database import SharedJob
from test_main import app, client, catalog_admin


def test_ingestion_preserves_quotes_logic_and_preferred():
    job = m.prepare_job({'description': '岗位职责\n负责Java或Python开发；有Redis经验优先\n福利待遇\n提供Java培训', 'education': '本科及以上'})
    profile = m.stored_profile(job)
    assert any(r.source == '负责Java或Python开发' and r.importance == 'core' for r in profile.requirements)
    assert any(r.source == '有Redis经验优先' and r.importance == 'preferred' for r in profile.requirements)
    assert not any('培训' in r.source for r in profile.requirements)
    assert any(r.source == '本科及以上' and r.objective and r.hard for r in profile.requirements)
    assert all(r.source in m.job_text(job) for r in profile.requirements)


def test_admin_contract_validation_update_and_metadata_edit(client):
    admin = catalog_admin(client)
    data = {'title': '开发', 'description': 'Java开发', 'source_url': 'https://example.com', 'status': 'needs_review', 'category': 'full_time'}
    supplied = {'job_type': 'graduate', 'requirements': [{'label': 'Java', 'source': 'Java开发', 'dimension': 'skill', 'importance': 'normal'}]}
    response = admin.post('/api/v1/admin/jobs', json={**data, 'matching_profile': supplied})
    assert response.status_code == 201, response.text
    old = response.json()
    assert old['matching_profile']['requirements'][0]['importance'] == 'normal'
    response = admin.patch('/api/v1/admin/jobs/'+old['id'], json={**data, 'location': '郑州', 'revision': old['revision']})
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed['matching_profile'] == old['matching_profile']
    response = admin.patch('/api/v1/admin/jobs/'+old['id'], json={**data, 'description': 'Python开发', 'revision': changed['revision'], 'matching_profile': old['matching_profile'], 'matching_profile_hash': old['matching_profile_hash']})
    assert response.status_code == 200, response.text
    assert response.json()['matching_profile_hash'] != old['matching_profile_hash']
    assert response.json()['matching_profile']['requirements'][0]['source'] == 'Python开发'
    supplied['requirements'][0]['source'] = '不存在的要求'
    assert admin.post('/api/v1/admin/jobs', json={**data, 'matching_profile': supplied}).status_code == 422


def test_stale_or_missing_contract_never_extracts_at_match(client, monkeypatch):
    monkeypatch.setattr(m.llm, 'resolve', lambda: llm.ModelConfig('deepseek', 'test', 'http://localhost', 'key'))
    monkeypatch.setattr(m, 'extract', lambda *a: pytest.fail('matching must not extract JD'))
    with client.app.state.sessions() as session:
        with pytest.raises(llm.ModelError) as error:
            m.match_many(session, [{'id': '1', 'description': 'Java开发'}], {'text': 'Java'}, 'owner')
        assert error.value.code == 'requirements_pending'
    old = m.prepare_job({'description': 'Java开发'})
    with pytest.raises(llm.ModelError):
        m.stored_profile({**old, 'description': 'Python开发'})


def test_backfill_is_idempotent_and_does_not_change_jd(client, monkeypatch):
    monkeypatch.setattr(m.llm, 'generate', lambda *a: pytest.fail('backfill must not use AI'))
    with client.app.state.sessions.begin() as session:
        session.add(SharedJob(id='legacy', source_key='legacy', payload={'description': 'Java开发', 'title': '开发'}))
    result = backfill(client.app.state.sessions)
    assert result['updated'] == 1
    assert backfill(client.app.state.sessions)['updated'] == 0
    with client.app.state.sessions() as session:
        job = session.scalar(select(SharedJob)).payload
        assert job['description'] == 'Java开发'
        assert m.stored_profile(job).requirements



def test_flat_jd_splits_mixed_conditions_without_losing_technical_requirements():
    jd = '岗位职责 1、负责Java后端开发 2、参与数据库查询优化 任职要求 1、本科及以上，掌握Java或Python，具备项目经验 2、Redis经验优先'
    profile = m.stored_profile(m.prepare_job({'description': jd, 'experience': '应届毕业生'}))
    assert any(r.dimension == 'skill' and 'Java后端开发' in r.source for r in profile.requirements)
    assert any(r.dimension == 'skill' and 'Java或Python' in r.source for r in profile.requirements)
    assert any(r.dimension == 'project' for r in profile.requirements)
    assert all(r.source in jd or r.source == '应届毕业生' for r in profile.requirements)
    assert not any(r.dimension == 'education' and 'Java' in r.source for r in profile.requirements)


def test_identity_only_is_not_scorable_and_has_no_ability_coverage():
    profile = m.Profile(job_type='graduate',requirements=[m.Requirement(label='应届毕业生',source='应届毕业生',dimension='experience',importance='normal',objective=True)])
    result = m.score({'text':'应届毕业生'},profile,m.Assessment(items=[m.Judgment(index=0,score=100,status='matched',evidence='应届毕业生',explanation='身份符合')]))
    assert not result['scorable']
    assert result['priority_score'] == 0
    assert result['coverage'] is None


def test_preferred_only_and_long_unparsed_jd_are_not_ready():
    assert m.prepare_job({'description': 'Redis经验优先'})['matching_profile_status'] == 'insufficient'
    job = m.prepare_job({'description': '负责开发' + '系统功能' * 400})
    assert job['matching_profile_status'] == 'needs_review'
    assert job['matching_profile_quality_issues'] == ['long_clause']


def test_repair_backup_idempotence_and_guarded_rollback(client, tmp_path):
    from app.repair_job_requirements import repair, rollback
    with client.app.state.sessions.begin() as session:
        session.add(SharedJob(id='repair-test',source_key='repair-test',payload={'description':'岗位职责 1、负责Java开发 任职要求 1、本科及以上，熟悉SQL'}))
    sessions = client.app.state.sessions
    backup = tmp_path / 'rollback.jsonl'
    assert repair(sessions)['updated'] == 1
    assert not backup.exists()
    assert repair(sessions, backup)['updated'] == 1
    assert repair(sessions, backup)['updated'] == 0
    assert rollback(sessions, backup)['restored'] == 1
    with sessions() as session:
        assert 'matching_profile' not in session.get(SharedJob, 'repair-test').payload


def test_manual_contract_is_preserved_during_metadata_update():
    job = m.prepare_job({'description':'负责Java开发'}, supplied={'job_type':'graduate','requirements':[{'label':'Java','source':'负责Java开发','dimension':'skill','importance':'normal'}]})
    changed = m.prepare_job({**job, 'location':'郑州'}, job)
    assert changed['matching_profile'] == job['matching_profile']
    assert changed['matching_profile_origin'] == 'manual'


@pytest.mark.parametrize('jd', ['岗位职责 1.负责.NET 8.0开发 2.熟悉C++', '岗位职责（一）负责销售客户维护（二）参与业务分析'])
def test_numbered_clauses_preserve_source_quotes(jd):
    profile = m.stored_profile(m.prepare_job({'description':jd}))
    assert len(profile.requirements) == 2
    assert all(r.source in jd for r in profile.requirements)


def test_flat_python_requirements_do_not_become_one_preferred_item():
    job=m.prepare_job({'description':'熟练使用Python，有三年以上开发经验 熟练使用fastAPI开发web系统 熟练使用PYQT进行桌面程序开发 公司从事人工智能项目开发，有大模型训练、微调等项目经验的优先录用'})
    assert job['matching_profile_status'] == 'ready'
    profile=m.stored_profile(job)
    assert any('fastAPI' in r.source and r.importance != 'preferred' for r in profile.requirements)
    assert any('PYQT' in r.source and r.importance != 'preferred' for r in profile.requirements)
