from unittest.mock import Mock
import pytest
from app.modules.matching import engine as m
from app.integrations import llm
from test_main import client, app, register, inputs, catalog_admin


def requirement(**changes):
    return m.Requirement(label='Java', source='Java开发', dimension='skill', importance='core', **changes)


def test_weighted_scores_optional_dimensions_bonus_and_missing():
    profile = m.Profile(job_type='graduate', requirements=[requirement(), m.Requirement(label='Redis',source='Redis优先',dimension='skill',importance='preferred'),m.Requirement(label='项目',source='项目开发',dimension='project',importance='normal')])
    resume = {'text':'熟悉Java；做过项目；算法比赛一等奖'}
    result = m.score(resume, profile, m.Assessment(items=[m.Judgment(index=0,score=60,status='partial',evidence='熟悉Java',explanation='自述'),m.Judgment(index=1,score=0,status='missing_evidence',explanation='未写'),m.Judgment(index=2,score=85,status='matched',evidence='做过项目',explanation='项目')],achievements=[m.Achievement(label='算法比赛',evidence='算法比赛一等奖',reason='相关')]))
    assert result['dimensions']['skill'] == 48
    assert result['priority_score'] == 66.3
    assert result['bonus'] == 1
    assert result['coverage'] == 85.7


def test_transferable_cap_objective_conflict_and_quote_grounding():
    result=m.score({'text':'Python项目'},m.Profile(job_type='graduate',requirements=[requirement()]),m.Assessment(items=[m.Judgment(index=0,score=85,status='partial',evidence='Python项目',explanation='可迁移',transferable_only=True)]))
    assert result['priority_score']==25
    with pytest.raises(llm.ModelError):
        m.score({'text':'Python项目'},m.Profile(job_type='graduate',requirements=[requirement()]),m.Assessment(items=[m.Judgment(index=0,score=85,status='matched',evidence='Java项目',explanation='编造')]))
    result=m.score({'text':'本科'},m.Profile(job_type='experienced',requirements=[m.Requirement(label='硕士',source='仅硕士',dimension='education',importance='core',objective=True,hard=True)]),m.Assessment(items=[m.Judgment(index=0,score=0,status='conflict',evidence='本科',explanation='明确冲突')]))
    assert result['conflict'] and not result['scorable']


def test_retry_only_transient_errors():
    action=Mock(side_effect=[llm.ModelError('timeout','timeout'),42])
    assert m.retry(action)==42 and action.call_count==2
    action=Mock(side_effect=llm.ModelError('authentication','bad'))
    with pytest.raises(llm.ModelError):m.retry(action)
    assert action.call_count==1


def test_evidence_identifier_reads_actual_resume_span():
    result=m.score({'text':'姓名：同学\n熟悉Java；开发校园平台'},m.Profile(job_type='graduate',requirements=[requirement()]),m.Assessment(items=[m.Judgment(index=0,score=60,status='partial',evidence='模型改写Java',evidence_index=1,explanation='自述')]))
    assert result['items'][0]['resume_evidence']=='熟悉Java'
    assert result['priority_score']==60
    with pytest.raises(llm.ModelError):
        m.score({'text':'Java'},m.Profile(job_type='graduate',requirements=[requirement()]),m.Assessment(items=[m.Judgment(index=0,score=60,status='partial',evidence_index=99,explanation='无效位置')]))


def test_source_line_is_used_without_fabricating_quote(monkeypatch):
    config=llm.ModelConfig('deepseek','test','http://localhost','key')
    monkeypatch.setattr(m.llm,'generate',lambda *a:m.Profile(job_type='graduate',requirements=[m.Requirement(label='Java',source='改写的引文',source_index=1,dimension='skill',importance='core')]))
    profile=m.extract({'title':'开发','description':'Java开发'},config)
    assert profile.requirements[0].source=='Java开发'


def test_invalid_assessment_is_corrected_once(client,monkeypatch):
    register(client)
    monkeypatch.setattr(m.llm,'resolve',lambda:llm.ModelConfig('deepseek','test','http://localhost','key'))
    monkeypatch.setattr(m,'extract',lambda *a:m.Profile(job_type='graduate',requirements=[requirement()]))
    invalid=m.Assessment(items=[m.Judgment(index=0,score=85,status='matched',evidence='不存在',explanation='错误引用')])
    valid=m.Assessment(items=[m.Judgment(index=0,score=60,status='partial',evidence='Java',explanation='自述')])
    evaluate=Mock(side_effect=[invalid,valid]);monkeypatch.setattr(m,'assess',evaluate)
    with client.app.state.sessions() as session:
        result=m.match_many(session,[m.prepare_job({'id':'job1','title':'开发','description':'Java开发'})],{'id':'resume1','text':'熟悉Java'},'owner')
        assert result[0]['priority_score']==60 and evaluate.call_count==2


def test_preferred_achievements_no_double_count_and_cap():
    resume={'text':'Java项目；算法竞赛证书；'+ ';'.join(f'比赛{i}' for i in range(8))}
    profile=m.Profile(job_type='graduate',requirements=[requirement()])
    achievements=[m.Achievement(label=f'比赛{i}',evidence=f'比赛{i}',reason='相关') for i in range(8)]
    achievements.insert(0,m.Achievement(label='同一项目',evidence='Java项目',reason='已计分'))
    result=m.score(resume,profile,m.Assessment(items=[m.Judgment(index=0,score=100,status='matched',evidence='Java项目',explanation='符合')],achievements=achievements))
    assert result['bonus']==5 and result['priority_score']==100


def test_fifty_results_and_no_partial_result_on_failure(client,monkeypatch):
    from uuid import uuid4
    from app.database import SharedJob,Resource
    from sqlalchemy import select
    register(client);_,version,_=inputs(client)
    monkeypatch.setattr(m.llm,'resolve',lambda:llm.ModelConfig('deepseek','test','http://localhost','key'))
    with client.app.state.sessions() as session:
        for i in range(55):
            job_id=str(uuid4())
            session.add(SharedJob(id=job_id,source_key=job_id,payload={'title':f'岗位{i}','description':'Java开发','status':'published','active':True,'admin_edited':True,'source_url':'https://example.com'}))
        session.commit()
    monkeypatch.setattr(m,'candidates',lambda s,j,r,o:j)
    monkeypatch.setattr(m,'rerank',lambda j,q:j)
    monkeypatch.setattr(m,'match_many',lambda s,j,r,o:[{'job':x,'priority_score':20+i,'coverage':0,'items':[]} for i,x in enumerate(j)])
    response=client.post('/api/v1/job-matching/recommendations',json={'resume_version_id':version['id']})
    assert response.status_code==201,response.text
    assert len(response.json()['jobs'])==50
    assert response.json()['jobs'][0]['priority_score']>=response.json()['jobs'][-1]['priority_score']
    monkeypatch.setattr(m,'match_many',Mock(side_effect=llm.ModelError('upstream','失败')))
    visible_id = response.json()['jobs'][0]['job']['id']
    with client.app.state.sessions() as session:
        row = session.get(SharedJob, visible_id)
        row.payload = {**row.payload, 'card_summary': {**row.payload['card_summary'], 'status': 'ready', 'duties': [], 'qualifications': []}}
        session.commit()
    repeated = client.post('/api/v1/job-matching/recommendations',json={'resume_version_id':version['id']})
    assert repeated.status_code == 201
    assert repeated.json()['jobs'][0]['job']['card_summary']['status'] == 'ready'
    m.match_many.assert_not_called()
    with client.app.state.sessions() as session:
        row=session.get(Resource,version['id']);row.payload={**row.payload,'text':row.payload['text']+' changed'};session.commit()
    assert client.post('/api/v1/job-matching/recommendations',json={'resume_version_id':version['id']}).status_code==502
    with client.app.state.sessions() as session:
        assert len(list(session.scalars(select(Resource).where(Resource.kind=='job_matching'))))==1


def test_detail_ownership_saved_resume_cache_and_revision(client,monkeypatch):
    register(client)
    _,version,_=inputs(client)
    admin=catalog_admin(client)
    admin.post('/api/v1/admin/jobs',json={'title':'Java岗','company':'公司','location':'郑州','salary':'6000','education':'本科','category':'full_time','description':'Java开发','source_url':'https://example.com','status':'published'})
    monkeypatch.setattr(m,'candidates',lambda session,jobs,resume,owner:jobs)
    reranking=Mock(side_effect=lambda jobs,query:jobs)
    monkeypatch.setattr(m,'rerank',reranking)
    monkeypatch.setattr(m.llm,'resolve',lambda:llm.ModelConfig('deepseek','test','http://localhost','key'))
    extraction=Mock(return_value=m.Profile(job_type='graduate',requirements=[requirement()]))
    evaluation=Mock(side_effect=lambda resume,profile,config:m.Assessment(items=[m.Judgment(index=i,score=60 if not req.objective else 100,status='partial' if not req.objective else 'matched',evidence='SQL',explanation='自述') for i,req in enumerate(profile.requirements)]))
    monkeypatch.setattr(m,'extract',extraction);monkeypatch.setattr(m,'assess',evaluation)
    response=client.post('/api/v1/job-matching/recommendations',json={'resume_version_id':version['id']})
    assert response.status_code==201,response.text
    result=response.json();entry=result['jobs'][0]
    assert 60 <= entry['priority_score'] <= 100
    assert extraction.call_count == 0
    url=f"/api/v1/job-matching/{result['id']}/jobs/{entry['job']['id']}"
    assert client.get(url).json()['priority_score']==entry['priority_score']
    client.post('/api/v1/job-matching/recommendations',json={'resume_version_id':version['id']})
    assert evaluation.call_count==1
    assert reranking.call_count==1
    with client.app.state.sessions() as session:
        from app.database import Resource
        row=session.get(Resource,version['id']);row.payload={**row.payload,'text':row.payload['text']+' 新版本'};session.commit()
    assert client.post('/api/v1/job-matching/recommendations',json={'resume_version_id':version['id']}).status_code==201
    assert evaluation.call_count==2
    assert reranking.call_count==2
    client.post('/api/v1/auth/logout');register(client,'second-matcher')
    assert client.get(url).status_code==404


def test_recommendation_cache_scope_and_invalidation(monkeypatch):
    monkeypatch.setattr(m.llm,'resolve',lambda:llm.ModelConfig('deepseek','test','http://localhost','key'))
    job={'id':'job','description':'Java开发','active':True}
    resume={'id':'resume','text':'Java项目'}
    key=m.recommendation_key([job],resume,'owner',{})
    assert key==m.recommendation_key([job],resume,'owner',{})
    assert key!=m.recommendation_key([job],resume,'other',{})
    assert key!=m.recommendation_key([job],{**resume,'text':'Python'},'owner',{})
    assert key!=m.recommendation_key([{**job,'description':'Python开发'}],resume,'owner',{})
    assert key!=m.recommendation_key([job],resume,'owner',{'keyword':'Java'})
    assert key!=m.recommendation_key([],resume,'owner',{})
    assert key!=m.recommendation_key([{**job,'matching_profile':{'requirements':[]}}],resume,'owner',{})


def test_display_only_updates_preserve_recommendation_cache(monkeypatch):
    monkeypatch.setattr(m.llm, 'resolve', lambda: llm.ModelConfig('deepseek', 'test', 'http://localhost', 'key'))
    job = m.prepare_job({'id': 'job', 'title': '开发', 'description': 'Java开发'})
    resume = {'id': 'resume', 'text': 'Java项目'}
    before = m.recommendation_key([job], resume, 'owner', {})
    assert before == m.recommendation_key([{**job, 'card_summary': {'status': 'ready', 'updated_at': 'later'}}], resume, 'owner', {})
    assert before != m.recommendation_key([{**job, 'education': '硕士'}], resume, 'owner', {})


def test_equivalent_requirements_evaluated_once(client, monkeypatch):
    register(client)
    monkeypatch.setattr(m.llm, 'resolve', lambda: llm.ModelConfig('deepseek', 'test', 'http://localhost', 'key'))
    evaluate = Mock(return_value=m.Assessment(items=[m.Judgment(index=0, score=60, status='partial', evidence='Java', explanation='自述')]))
    monkeypatch.setattr(m, 'assess', evaluate)
    jobs = [m.prepare_job({'id': str(i), 'title': '开发', 'description': 'Java开发'}) for i in range(8)]
    with client.app.state.sessions() as session:
        results = m.match_many(session, jobs, {'id': 'resume', 'text': '熟悉Java'}, 'owner')
        assert len(results) == 8
        assert evaluate.call_count == 1
        assert all(r['priority_score'] == 60 for r in results)


@pytest.mark.parametrize('fails', [False, True])
def test_stream_emits_verified_progress_then_committed_completion(client, monkeypatch, fails):
    import json
    from uuid import uuid4
    from app.database import SharedJob, Resource
    from sqlalchemy import select
    register(client)
    _, version, _ = inputs(client)
    monkeypatch.setattr(m.llm, 'resolve', lambda: llm.ModelConfig('deepseek','test','http://localhost','key'))
    with client.app.state.sessions() as session:
        job_id = str(uuid4())
        session.add(SharedJob(id=job_id, source_key=job_id, payload={'title':'Java', 'description':'Java development', 'status':'published', 'active':True, 'admin_edited':True}))
        session.commit()
    monkeypatch.setattr(m, 'candidates', lambda s,j,r,o:j)
    monkeypatch.setattr(m, 'rerank', lambda j,q:j)
    def evaluate(s, jobs, resume, owner, progress):
        result = [{'job':j, 'priority_score':85, 'coverage':100, 'items':[]} for j in jobs]
        progress(result)
        if fails:
            raise llm.ModelError('upstream', 'model unavailable')
        return result
    monkeypatch.setattr(m, 'match_many', evaluate)
    response = client.post('/api/v1/job-matching/recommendations', json={'resume_version_id':version['id']}, headers={'Accept':'application/x-ndjson'})
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[0]['type'] == 'progress'
    assert events[0]['result']['id'] == ''
    assert events[0]['result']['jobs'][0]['priority_score'] == 85
    with client.app.state.sessions() as session:
        saved = list(session.scalars(select(Resource).where(Resource.kind=='job_matching')))
        if fails:
            assert events[-1]['detail']['code'] == 'upstream'
            assert not saved
        else:
            assert events[-1]['type'] == 'complete'
            assert saved[0].id == events[-1]['result']['id']


def test_matching_publishes_each_verified_result_before_slowest_finishes(client, monkeypatch):
    import threading
    register(client)
    monkeypatch.setattr(m.llm, 'resolve', lambda: llm.ModelConfig('deepseek','test','http://localhost','key'))
    first_published = threading.Event()
    def assess(resume, profile, config):
        if 'slow' in profile.requirements[0].label:
            assert first_published.wait(2), 'slow evaluation blocked initial publication'
        return m.Assessment(items=[m.Judgment(index=0, score=85, status='matched', evidence='Java', explanation='project')])
    monkeypatch.setattr(m, 'assess', assess)
    jobs = [m.prepare_job({'id':name,'description':f'Java {name} development'}) for name in ('fast','slow')]
    updates = []
    def progress(items):
        updates.append([item['job']['id'] for item in items])
        if updates[-1] == ['fast']:
            first_published.set()
    with client.app.state.sessions() as session:
        results = m.match_many(session, jobs, {'id':'resume','text':'Java'}, 'owner', progress=progress)
    assert len(results) == 2
    assert ['fast'] in updates
    assert updates[-1] == ['fast','slow']


def test_combination_snapshots_skip_retrieval_and_reuse_result_id(client, monkeypatch):
    register(client)
    _, version, _ = inputs(client)
    monkeypatch.setattr(m.llm, 'resolve', lambda: llm.ModelConfig('deepseek','test','http://localhost','key'))
    retrieve = Mock(return_value=[])
    monkeypatch.setattr(m, 'candidates', retrieve)
    payload = {'resume_version_id':version['id']}
    first = client.post('/api/v1/job-matching/recommendations',json=payload).json()
    monkeypatch.setattr(m, 'recommendation_key', Mock(side_effect=AssertionError('full catalogue hash should be skipped')))
    repeated = client.post('/api/v1/job-matching/recommendations',json=payload)
    assert repeated.status_code == 201
    assert repeated.json()['id'] == first['id']
    retrieve.assert_not_called()
    monkeypatch.setattr(m, 'recommendation_key', lambda *args: m.digest(args[3]))
    expectation = client.post('/api/v1/job-expectations',json={'filters':{'locations':['Beijing']}}).json()
    selected = {**payload, 'expectation_id':expectation['id']}
    second = client.post('/api/v1/job-matching/recommendations',json=selected).json()
    assert second['id'] != first['id']
    assert client.post('/api/v1/job-matching/recommendations',json=selected).json()['id'] == second['id']
    assert client.post('/api/v1/job-matching/recommendations',json=payload).json()['id'] == first['id']
    client.patch('/api/v1/job-expectations/'+expectation['id'],json={'revision':expectation['revision'],'filters':{'locations':['Shanghai']}})
    assert client.post('/api/v1/job-matching/recommendations',json=selected).json()['id'] != second['id']


def test_snapshot_keys_isolate_resume_expectations_and_catalogue_changes(client, monkeypatch):
    from app.database import SharedJob
    register(client)
    monkeypatch.setattr(m.llm, 'resolve', lambda: llm.ModelConfig('deepseek','test','http://localhost','key'))
    with client.app.state.sessions() as session:
        resume = {'id':'r','text':'Java'}
        base = m.snapshot_key(session,resume,'owner',{'expectation_id':'one'})
        assert base != m.snapshot_key(session,resume,'other',{'expectation_id':'one'})
        assert base != m.snapshot_key(session,{**resume,'text':'Python'},'owner',{'expectation_id':'one'})
        assert base != m.snapshot_key(session,resume,'owner',{'expectation_id':'two'})
        assert base != m.snapshot_key(session,resume,'owner',{'expectation_id':'one','keyword':'Java'})
        assert base != m.snapshot_key(session,resume,'owner',{'expectation_id':'one','expectation_groups':[{'locations':['Beijing']}]})
        session.add(SharedJob(id='snapshot-job',source_key='snapshot-job',payload={'description':'Java development'}))
        session.flush()
        assert base != m.snapshot_key(session,resume,'owner',{'expectation_id':'one'})
