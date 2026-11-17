from unittest.mock import Mock
import pytest
from app import job_matching as m, llm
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
        result=m.match_many(session,[{'id':'job1','title':'开发','description':'Java开发'}],{'id':'resume1','text':'熟悉Java'},'owner')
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
    assert client.post('/api/v1/job-matching/recommendations',json={'resume_version_id':version['id']}).status_code==502
    with client.app.state.sessions() as session:
        assert len(list(session.scalars(select(Resource).where(Resource.kind=='job_matching'))))==1


def test_detail_ownership_saved_resume_cache_and_revision(client,monkeypatch):
    register(client)
    _,version,_=inputs(client)
    admin=catalog_admin(client)
    admin.post('/api/v1/admin/jobs',json={'title':'Java岗','company':'公司','location':'郑州','salary':'6000','education':'本科','category':'full_time','description':'Java开发','source_url':'https://example.com','status':'published'})
    monkeypatch.setattr(m,'candidates',lambda session,jobs,resume,owner:jobs)
    monkeypatch.setattr(m,'rerank',lambda jobs,query:jobs)
    monkeypatch.setattr(m.llm,'resolve',lambda:llm.ModelConfig('deepseek','test','http://localhost','key'))
    extraction=Mock(return_value=m.Profile(job_type='graduate',requirements=[requirement()]))
    evaluation=Mock(side_effect=lambda resume,profile,config:m.Assessment(items=[m.Judgment(index=0,score=60,status='partial',evidence='SQL',explanation='自述')]))
    monkeypatch.setattr(m,'extract',extraction);monkeypatch.setattr(m,'assess',evaluation)
    response=client.post('/api/v1/job-matching/recommendations',json={'resume_version_id':version['id']})
    assert response.status_code==201,response.text
    result=response.json();entry=result['jobs'][0]
    assert entry['priority_score']==60
    url=f"/api/v1/job-matching/{result['id']}/jobs/{entry['job']['id']}"
    assert client.get(url).json()['priority_score']==60
    client.post('/api/v1/job-matching/recommendations',json={'resume_version_id':version['id']})
    assert evaluation.call_count==1
    with client.app.state.sessions() as session:
        from app.database import Resource
        row=session.get(Resource,version['id']);row.payload={**row.payload,'text':row.payload['text']+' 新版本'};session.commit()
    assert client.post('/api/v1/job-matching/recommendations',json={'resume_version_id':version['id']}).status_code==201
    assert evaluation.call_count==2
    client.post('/api/v1/auth/logout');register(client,'second-matcher')
    assert client.get(url).status_code==404
