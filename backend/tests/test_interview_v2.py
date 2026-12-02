"""V2 frozen rubric, evidence, staged retry and internal bank contracts."""
from copy import deepcopy
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.modules.interviews import engine as v2
from app.integrations import llm
from app.database import Resource
from app.modules.interviews.voice import Coordinator
from test_voice_interview import voice
from test_main import app, client, signed, inputs, catalog_admin, register


def record(raw=3):
    items = v2.rubric()
    turns, questions = [], []
    for i, item in enumerate(items):
        answer = f"回答{i}，我通过独立验证记录了项目的行动与结果。"
        score = {'indicator_id': item['id'], 'raw_score': raw, 'reason': '回答依据',
                 'evidence': [{'turn_id': str(i), 'quote': answer}]}
        turns.append({'id': str(i), 'answer': answer, 'question': '请描述过程', 'topic': str(i),
                      'module': item['module'], 'assessment_status': 'done', 'feedback': {'scores': [score]}})
        questions.append({'question': '请描述过程', 'topic': str(i), 'module': item['module'], 'indicator_ids': [item['id']], 'anchors': v2.ANCHORS})
    return {'scoring_version': v2.VERSION, 'rubric': items, 'turns': turns, 'status': 'active',
            'question_snapshots': questions, 'job_snapshot': {'title': '开发', 'description': '开发岗位'},
            'resume_snapshot': {'text': '开发经历'}, 'plan': {}, 'bank_snapshots': [],
            'target_minutes': 40, 'elapsed_seconds': 100, 'provider': 'deepseek', 'model': 'test',
            'questions': ['请描述过程'] * len(turns), 'topics': [str(i) for i in range(len(turns))],
            'modules': [i['module'] for i in items], 'question_index': len(turns), 'interaction': 'voice'}


@pytest.mark.parametrize('raw,total', [(1, 20), (3, 60), (5, 100)])
def test_fixed_denominator_and_core_thresholds(raw, total):
    summary = v2.calculate(record(raw))
    assert summary['average'] == total
    assert summary['coverage'] == 1
    assert len(summary['indicators']) == 18
    assert [m['weight'] for m in summary['module_scores']] == [10, 30, 30, 15, 15]
    if raw == 3:
        assert summary['core_score'] == 42
        assert summary['grade'] == '需补强核心能力'


def test_report_example_is_71_not_an_average_of_questions():
    current = record()
    for turn, item in zip(current['turns'], current['rubric']):
        turn['feedback']['scores'][0]['raw_score'] = [4, 4, 3, 4, 3][list(v2.MODULES).index(item['module'])]
        turn['weight'] = 1.5  # V1 artifacts cannot affect the new formula.
    result = v2.calculate(current)
    assert result['average'] == 71
    assert result['core_score'] == 50
    assert result['grade'] == '基本具备，仍需补强'
    current['turns'].append(deepcopy(current['turns'][-1]))
    assert v2.calculate(current)['average'] == 71


def test_unassessed_is_not_zero_and_cannot_produce_total():
    current = record()
    current['turns'] = current['turns'][:1]
    result = v2.calculate(current)
    assert result['average'] is None
    assert result['coverage'] == .1
    assert len(result['missing']) == 17
    assert result['indicators'][1]['raw_score'] is None
    assert v2.calculate(current, [])['coverage'] == 0


@pytest.fixture()
def model(monkeypatch):
    monkeypatch.setattr(llm, 'resolve', lambda *a, **k: llm.ModelConfig('deepseek', 'test', 'http://127.0.0.1:1', 'test-only'))
    def generate(schema, task, context, config):
        if schema is v2.InterviewPlan:
            return schema(adaptations=[{'id': 'tools', 'description': '口述SQL调试与验证'}], focus=['经历', '专业'])
        if schema is v2.EvidenceAssessment:
            if 'turn_id' in context:
                return schema(scores=[{'indicator_id': context['question_snapshot']['indicator_ids'][0], 'raw_score': 3,
                                      'evidence': [{'turn_id': context['turn_id'], 'quote': context['answer']}], 'reason': '说明了过程'}])
            return schema(scores=[])
        if schema is v2.Question:
            return schema(action='finish')
        if schema is v2.ReverseResponse:
            return schema(answer='岗位未提供此信息。')
        from app.modules.interviews.adaptive import CoachReview
        if schema is CoachReview:
            return schema(suggestions=['补充真实验证过程'])
        raise AssertionError(schema)
    monkeypatch.setattr(llm, 'generate', generate)
    return generate


def test_plan_snapshot_and_api_hide_references_and_keep_defaults(signed, model):
    _, resume, job = inputs(signed)
    response = signed.post('/api/v1/interviews', json={'resume_version_id': resume['id'], 'job_id': job['id'], 'mode': 'model'})
    assert response.status_code == 201, response.text
    data = response.json()
    assert data['scoring_version'] == v2.VERSION
    assert data['target_minutes'] == 40
    assert data['questions'] == ['请做一个简短的自我介绍。']
    assert 'question_snapshots' not in data and 'bank_snapshots' not in data
    assert all('anchors' not in item for item in data['rubric'])
    assert next(i for i in data['rubric'] if i['id'] == 'tools')['description'] == '口述SQL调试与验证'
    assert signed.get(f"/api/v1/interviews/{data['id']}/export").json() == data
    register(signed, 'different-user')
    assert signed.get(f"/api/v1/interviews/{data['id']}/review").status_code == 404
    assert signed.post(f"/api/v1/interviews/{data['id']}/retry").status_code == 404


def persist(app, payload):
    with app.state.sessions() as session:
        # owner must exist because SQLite can enforce FK constraints.
        from app.database import User
        owner = session.query(User).first()
        rid = str(uuid4())
        session.add(Resource(id=rid, owner_id=owner.id, kind='interview', payload={**payload, 'id': rid}))
        session.commit()
        return rid


def load(app, rid):
    with app.state.sessions() as session:
        return deepcopy(session.get(Resource, rid).payload)


def test_worker_saves_stage_and_retries_coach_without_rescoring(signed, app, model, monkeypatch):
    current = record()
    current.update(status='reviewing', pending_finish=True)
    rid = persist(app, current)
    coordinator = Coordinator(app.state.sessions)
    coordinator.work(rid, 'summary')
    assert 'final_assessment' in load(app, rid)
    def fail(*a):
        raise RuntimeError('provider unavailable')
    monkeypatch.setattr(llm, 'generate', fail)
    coordinator.work(rid, 'summary')
    assert load(app, rid)['voice_error'] == 'summary_failed'
    assert load(app, rid)['status'] == 'reviewing'
    assert signed.post(f'/api/v1/interviews/{rid}/retry').status_code == 200
    calls = []
    def only_coach(schema, *args):
        calls.append(schema)
        return model(schema, *args)
    monkeypatch.setattr(llm, 'generate', only_coach)
    coordinator.work(rid, 'summary')
    data = load(app, rid)
    assert data['status'] == 'completed'
    assert data['summary']['average'] is None
    assert [c.__name__ for c in calls] == ['CoachReview']
    public = signed.get(f'/api/v1/interviews/{rid}/review').json()
    assert 'final_assessment' not in public
    assert all('anchors' not in i for i in public['summary']['indicators'])


def test_reverse_is_optional_and_does_not_score(signed, app, model):
    current = record()
    current['pending_question'] = True
    rid = persist(app, current)
    coordinator = Coordinator(app.state.sessions)
    coordinator.work(rid, 'question')
    data = load(app, rid)
    assert data['modules'][-1] == '反向提问'
    data['turns'].append({'id': 'reverse', 'question': data['questions'][-1], 'answer': '跳过反向提问', 'kind': 'reverse',
                          'assessment_status': 'pending', 'module': '反向提问'})
    data.update(question_index=len(data['turns']), pending_question=True)
    with app.state.sessions() as session:
        row = session.get(Resource, rid)
        row.payload = data
        session.commit()
    coordinator.work(rid, 'assess')
    coordinator.work(rid, 'question')
    data = load(app, rid)
    assert data['turns'][-1]['feedback']['scores'] == []
    assert data['pending_closing'] is True and data['completion_reason'] == 'natural'


def test_late_question_cannot_revive_early_finish(signed, app, model, monkeypatch):
    current = record()
    current['pending_question'] = True
    rid = persist(app, current)
    def finish_during_generation(*args):
        with app.state.sessions() as session:
            row = session.get(Resource, rid)
            row.payload = {**row.payload, 'status': 'reviewing', 'pending_finish': True, 'pending_question': False}
            session.commit()
        return {'action': 'finish'}
    monkeypatch.setattr(v2, 'ask', finish_during_generation)
    Coordinator(app.state.sessions).work(rid, 'question')
    assert load(app, rid)['status'] == 'reviewing'
    assert not load(app, rid).get('pending_closing')


def test_evidence_must_be_real_mapped_and_unique(model, monkeypatch):
    current = record()
    def invented(schema, *args):
        return schema(scores=[{'indicator_id': 'introduction', 'raw_score': 5, 'reason': '不可采信',
                               'evidence': [{'turn_id': '0', 'quote': '不在原文'}]}])
    monkeypatch.setattr(llm, 'generate', invented)
    with pytest.raises(HTTPException):
        v2.assess(current, 0, None)
    with pytest.raises(HTTPException):
        v2.final_assessment(current, None)


def test_followups_are_capped_and_bank_is_preferred(model, monkeypatch):
    current = record()
    last = current['question_snapshots'][-1]
    last.update(module=v2.MODULES[2], topic='调试', followup_count=2)
    def question(schema, *args):
        return schema(action='ask', question='如何排查', module=v2.MODULES[2], topic='调试', indicator_ids=['tools'],
                      reference_answer='定位与验证', reference_points=['定位'], anchors=v2.ANCHORS)
    monkeypatch.setattr(llm, 'generate', question)
    with pytest.raises(HTTPException):
        v2.ask(current, 120, None)
    last['topic'] = '其他'
    current['bank_snapshots'] = [{'id': 'admin-question', 'version': 4, 'question': '如何诊断SQL慢查询？', 'module': v2.MODULES[2],
                                  'indicator_ids': ['tools'], 'reference_answer': '分析执行计划', 'reference_points': ['执行计划'], 'anchors': v2.ANCHORS}]
    decision = v2.ask(current, 120, None)
    assert decision['source'] == 'admin' and decision['bank_version'] == 4
    assert decision['reference_answer'] == '分析执行计划'


def test_internal_bank_permissions_validation_versioning_and_snapshot(signed, app, model):
    path = '/api/v1/admin/interview-questions'
    assert signed.get(path).status_code == 403
    admin = catalog_admin(signed)
    payload = {'question': '如何验证SQL查询？', 'module': '岗位专业能力', 'indicator_ids': ['tools'],
               'job_keywords': ['数据'], 'reference_answer': '执行计划和对照测试', 'reference_points': ['执行计划'], 'anchors': v2.ANCHORS}
    bad = admin.post(path, json={**payload, 'indicator_ids': ['learning']})
    assert bad.status_code == 422
    created = admin.post(path, json=payload)
    assert created.status_code == 201, created.text
    row = created.json()
    assert row['version'] == 1
    _, resume, job = inputs(signed)
    result = signed.post('/api/v1/interviews', json={'resume_version_id': resume['id'], 'job_id': job['id'], 'mode': 'model'}).json()
    frozen = load(app, result['id'])['bank_snapshots']
    assert frozen[0]['reference_answer'] == payload['reference_answer']
    assert admin.put(path + '/' + row['id'], json={**payload, 'version': 2}).status_code == 409
    updated = admin.put(path + '/' + row['id'], json={**payload, 'version': 1, 'reference_answer': '新参考答案'})
    assert updated.status_code == 200 and updated.json()['version'] == 2
    assert admin.delete(path + '/' + row['id']).status_code == 204
    assert load(app, result['id'])['bank_snapshots'] == frozen


def test_v2_submitted_transcript_cannot_be_rewritten(signed, app, model):
    rid = persist(app, record())
    response = signed.patch(f'/api/v1/interviews/{rid}/turns/{uuid4()}/transcript', json={'text': '修改'})
    assert response.status_code == 409

@pytest.fixture()
def voice_v2(client, voice, model):
    from app.database import Resource
    from app.modules.interviews import engine as v2
    with client.app.state.sessions() as session:
        row = session.get(Resource, voice['id'])
        data = deepcopy(row.payload)
        data.update(scoring_version=v2.VERSION, rubric=v2.rubric(), plan={'focus': ['经历']},
                    question_snapshots=[{'question': data['questions'][0], 'module': data['modules'][0],
                                         'topic': '自我介绍', 'indicator_ids': ['introduction'],
                                         'reference_answer': '', 'anchors': v2.ANCHORS}])
        row.payload = data
        session.commit()
    return client.get('/api/v1/interviews/' + voice['id']).json()


@pytest.mark.parametrize('text_only', [False, True])
def test_v2_voice_submission_reverse_and_natural_closing(client, voice_v2, text_only):
    from test_voice_interview import connect, control, until, finish_opening_and_first_question, wait_interview
    root, ticket = connect(client, voice_v2)
    with client.websocket_connect(ticket['url'], subprotocols=ticket['protocols'], headers={'origin': 'http://127.0.0.1:5173'}) as ws:
        until(ws, 'ready')
        finish_opening_and_first_question(ws)
        control(ws, 'pause')
        until(ws, 'paused')
        control(ws, 'text_answer', text='我用SQL分析数据并验证结果。', submission_id='first-v2', question_index=0)
        saved = until(ws, 'answer_saved')['interview']
        assert saved['turns'][0]['answer'] == '我用SQL分析数据并验证结果。'
        assert 'feedback' not in saved['turns'][0]
        state = wait_interview(client, root, lambda r: not r.get('pending_question'))
        assert state['modules'][-1] == '反向提问'
        control(ws, 'text_question', question_index=1)
        until(ws, 'listening')
        control(ws, 'text_answer', text='跳过反向提问', submission_id='reverse-v2', question_index=1)
        until(ws, 'answer_saved')
        wait_interview(client, root, lambda r: r.get('pending_closing'))
        control(ws, 'text_closing' if text_only else 'play_closing')
        if text_only:
            assert until(ws, 'question_text')['purpose'] == 'closing'
            control(ws, 'text_closing_finished')
        else:
            assert until(ws, 'audio_start')['purpose'] == 'closing'
            until(ws, 'audio_end')
            control(ws, 'playback_started')
            import time
            time.sleep(.15)
            control(ws, 'closing_finished')
        wait_interview(client, root, lambda r: r['status'] == 'completed')
    review = client.get(root + '/review').json()
    assert review['summary']['average'] is None
    assert review['summary']['early_end'] is False
    assert review['turns'][1]['feedback']['scores'] == []
    assert review['completion_reason'] == 'natural'


def test_question_bank_migration_roundtrip_preserves_v1_payload(tmp_path, monkeypatch):
    from pathlib import Path
    import json
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text, inspect
    url = f"sqlite:///{(tmp_path / 'bank.db').as_posix()}"
    monkeypatch.setenv('DATABASE_URL', url)
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    command.upgrade(config, '0005')
    engine = create_engine(url)
    payload = {'scoring_version': 'provisional-expression-v1', 'summary': {'average': 77}, 'turns': []}
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users (id,email,name,password_hash,is_admin) VALUES ('old','old','原有账号','hash',0)"))
        conn.execute(text("INSERT INTO resources (id,owner_id,kind,created_at,payload,revision) VALUES ('v1','old','interview','2026',:payload,1)"), {'payload': json.dumps(payload)})
    command.upgrade(config, 'head')
    assert 'interview_questions' in inspect(engine).get_table_names()
    with engine.connect() as conn:
        assert json.loads(conn.execute(text("SELECT payload FROM resources WHERE id='v1'")).scalar()) == payload
    command.downgrade(config, '0005')
    assert 'interview_questions' not in inspect(engine).get_table_names()
    with engine.connect() as conn:
        assert json.loads(conn.execute(text("SELECT payload FROM resources WHERE id='v1'")).scalar()) == payload
    engine.dispose()


def test_planning_failure_creates_no_empty_interview(signed, model, monkeypatch):
    _, resume, job = inputs(signed)
    def fail(*args):
        raise HTTPException(502, '规划失败，请重试')
    monkeypatch.setattr(llm, 'generate', fail)
    response = signed.post('/api/v1/interviews', json={'resume_version_id': resume['id'], 'job_id': job['id'], 'mode': 'model'})
    assert response.status_code == 502
    assert signed.get('/api/v1/interviews').json() == []


def test_v2_persist_before_ai_is_idempotent_and_pending_stage_retries(signed, model, app, monkeypatch):
    _, resume, job = inputs(signed)
    started = signed.post('/api/v1/interviews', json={'resume_version_id': resume['id'], 'job_id': job['id'], 'mode': 'model'}).json()
    root = '/api/v1/interviews/' + started['id']
    def fail(*args):
        raise RuntimeError('secret-provider-error')
    monkeypatch.setattr(llm, 'generate', fail)
    saved = signed.post(root + '/answers', json={'answer': '我使用SQL验证了结果。', 'question_index': 0, 'active_seconds': 32})
    assert saved.status_code == 200
    assert signed.post(root + '/answers', json={'answer': '重复提交', 'question_index': 0}).status_code == 409
    worker = Coordinator(app.state.sessions)
    worker.work(started['id'], 'assess')
    data = signed.get(root).json()
    assert data['voice_error'] == 'assess_failed'
    assert len(data['turns']) == 1 and data['elapsed_seconds'] == 32
    assert 'secret-provider-error' not in str(data)
    assert signed.post(root + '/retry').status_code == 200
    monkeypatch.setattr(llm, 'generate', model)
    worker.work(started['id'], 'assess')
    worker.work(started['id'], 'question')
    assert signed.get(root).json()['modules'][-1] == '反向提问'
    assert len(signed.get(root).json()['turns']) == 1


def test_partial_public_review_strips_internal_estimation_and_references():
    current = record()
    current['turns'][0]['feedback']['scores'][0]['verification'] = 'estimated'
    current['bank_snapshots'] = [{'reference_answer': '内部标准答案', 'source': 'admin'}]
    current['question_snapshots'][0]['reference_answer'] = '内部标准答案'
    public = v2.public(current, review=True)
    assert '内部标准答案' not in str(public)
    assert 'verification' not in str(public)
    assert all('anchors' not in i for i in public['summary']['indicators'])


@pytest.mark.parametrize('invalid', [True, 3.5, '3', 0, 6])
def test_raw_scores_must_be_integers_1_to_5(invalid):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        v2.IndicatorScore(indicator_id='tools', raw_score=invalid, reason='依据', evidence=[{'turn_id': '1', 'quote': '真实回答'}])


def test_time_is_display_only_and_invalid_extra_followup_is_replanned(monkeypatch):
    current = record()
    current['question_snapshots'][-1].update(module=v2.MODULES[2], topic='SQL调试', followup_count=2)
    contexts = []
    def generate(schema, task, context, config):
        contexts.append(context)
        assert 'remaining_seconds' not in context
        assert 'target_minutes' not in context
        if len(contexts) == 1:
            return schema(action='ask', question='继续调试？', module=v2.MODULES[2], topic='SQL调试',
                          indicator_ids=['tools'], reference_answer='验证', reference_points=['验证'], anchors=v2.ANCHORS, followup=True)
        assert context['validation_feedback']
        return schema(action='ask', question='如何测试接口边界？', module=v2.MODULES[2], topic='边界测试',
                      indicator_ids=['quality'], reference_answer='边界用例', reference_points=['边界'], anchors=v2.ANCHORS)
    monkeypatch.setattr(llm, 'generate', generate)
    result = v2.ask(current, -36000, None)
    assert result['topic'] == '边界测试' and result['followup_count'] == 0
    assert len(contexts) == 2


def test_preparation_does_not_send_time_budget_to_model(monkeypatch):
    def generate(schema, task, context, config):
        assert 'target_minutes' not in context
        return schema(adaptations=[], focus=['经历', '专业'])
    monkeypatch.setattr(llm, 'generate', generate)
    assert v2.prepare({'title': '开发', 'description': '开发'}, {'text': '简历'}, 15, None)['question_snapshots']


@pytest.mark.parametrize('text,expected', [
    ('你独立完成了哪些部分（如数据增强、SE注意力嵌入、超参数调整） ，哪些参考了他人？', '你独立完成了哪些部分，哪些参考了他人？'),
    ('如何验证效果(例如比较准确率)？', '如何验证效果？'),
    ('如何解释复杂度O(log n)与事务隔离（PostgreSQL 16）？', '如何解释复杂度O(log n)与事务隔离（PostgreSQL 16）？'),
])
def test_interview_question_removes_parenthetical_hints_only(text, expected):
    from app.modules.interviews.adaptive import question_text
    assert question_text(text) == expected


def test_existing_session_hides_hints_without_changing_internal_snapshot():
    current = record()
    current['questions'][0] = '你负责哪些部分（如后端、数据库）？'
    current['turns'][0]['question'] = current['questions'][0]
    public = v2.public(current)
    assert public['questions'][0] == '你负责哪些部分？'
    assert public['turns'][0]['question'] == '你负责哪些部分？'
    assert '（如' in current['questions'][0]


def test_generated_question_removes_hint_before_saving(model, monkeypatch):
    def generate(schema, task, context, config):
        assert '不添加括号' in task
        return schema(action='ask', question='如何验证查询（例如查看执行计划）？', module=v2.MODULES[2],
                      topic='SQL验证', indicator_ids=['tools'], reference_answer='查看执行计划',
                      reference_points=['验证'], anchors=v2.ANCHORS)
    monkeypatch.setattr(llm, 'generate', generate)
    assert v2.ask(record(), 0, None)['question'] == '如何验证查询？'


def test_invalid_question_retries_are_bounded_and_preserve_saved_answers(signed, app, model, monkeypatch):
    current = record()
    current['pending_question'] = True
    current['question_snapshots'][-1].update(module=v2.MODULES[2], topic='SQL', followup_count=2)
    rid = persist(app, current)
    calls = []
    def repeat(schema, task, context, config):
        calls.append(context)
        return schema(action='ask', question='继续SQL？', module=v2.MODULES[2], topic='SQL',
                      indicator_ids=['tools'], reference_answer='验证', reference_points=['验证'], anchors=v2.ANCHORS, followup=True)
    monkeypatch.setattr(llm, 'generate', repeat)
    worker = Coordinator(app.state.sessions)
    worker.work(rid, 'question')
    failed = load(app, rid)
    assert len(calls) == 3
    assert failed['voice_error'] == 'question_failed'
    assert failed['voice_error_code'] == 'validation'
    assert failed['voice_error_message']
    assert failed['turns'] == current['turns']
    assert failed['pending_question']
    response = signed.post(f'/api/v1/interviews/{rid}/retry')
    assert response.status_code == 200
    assert not any(key.startswith('voice_error') for key in load(app, rid))
    monkeypatch.setattr(llm, 'generate', model)
    worker.work(rid, 'question')
    assert load(app, rid)['modules'][-1] == '反向提问'
    assert load(app, rid)['turns'] == current['turns']

def test_assessment_repairs_invalid_evidence_before_blocking_next_question(monkeypatch):
    current = record()
    calls = []
    def generate(schema, prompt, context, config):
        calls.append(context)
        quote = '不在原文' if len(calls) == 1 else context['answer']
        return v2.EvidenceAssessment(scores=[{'indicator_id':'introduction','raw_score':3,'reason':'回答依据',
            'evidence':[{'turn_id':context['turn_id'],'quote':quote}]}],suggestion='补充细节')
    monkeypatch.setattr(llm, 'generate', generate)
    result = v2.assess(current, 0, None)
    assert len(calls) == 2
    assert calls[1]['validation_feedback']
    assert result['scores'][0]['evidence'][0]['quote'] == current['turns'][0]['answer']


def test_assessment_uses_only_current_indicators_and_retries_one_timeout(monkeypatch):
    calls = []
    def generate(schema, task, context, config):
        calls.append(context)
        assert [item['id'] for item in context['rubric']] == ['introduction']
        assert 'resume' not in context and 'job' not in context
        if len(calls) == 1:
            raise llm.ModelError('timeout', 'timeout', 504)
        return v2.EvidenceAssessment(scores=[], suggestion='补充回答')
    monkeypatch.setattr(llm, 'generate', generate)
    assert v2.assess(record(), 0, None)['scores'] == []
    assert len(calls) == 2


def test_assessment_timeout_retries_are_bounded(monkeypatch):
    calls = []
    def generate(*args):
        calls.append(1)
        raise llm.ModelError('timeout', 'timeout', 504)
    monkeypatch.setattr(llm, 'generate', generate)
    with pytest.raises(llm.ModelError):
        v2.assess(record(), 0, None)
    assert len(calls) == 2


def test_same_answer_excerpt_can_support_distinct_indicators(monkeypatch):
    current = record()
    current['question_snapshots'][0]['indicator_ids'] = ['role', 'contribution']
    def generate(schema, task, context, config):
        return v2.EvidenceAssessment(scores=[{'indicator_id':key,'raw_score':3,'reason':'对应指标依据',
            'evidence':[{'turn_id':context['turn_id'],'quote':context['answer']}]} for key in ['role','contribution']],suggestion='')
    monkeypatch.setattr(llm, 'generate', generate)
    assert len(v2.assess(current, 0, None)['scores']) == 2


def test_duplicate_excerpt_within_single_indicator_is_rejected(monkeypatch):
    def generate(schema, task, context, config):
        evidence={'turn_id':context['turn_id'],'quote':context['answer']}
        return v2.EvidenceAssessment(scores=[{'indicator_id':'introduction','raw_score':3,'reason':'依据',
            'evidence':[evidence,evidence]}],suggestion='')
    monkeypatch.setattr(llm, 'generate', generate)
    with pytest.raises(HTTPException):
        v2.assess(record(), 0, None)


def test_question_retry_explains_module_indicator_boundary(monkeypatch):
    calls = []
    def generate(schema, task, context, config):
        calls.append(context)
        if len(calls) > 1:
            assert 'tools' in context['validation_feedback'] and 'action' in context['validation_feedback']
        return v2.Question(action='ask',question='请描述项目中的方法。',module=v2.MODULES[1],topic='新项目',
            indicator_ids=['action','tools'] if len(calls)==1 else ['action'],reference_answer='说明方法',reference_points=['方法'],anchors=v2.ANCHORS)
    monkeypatch.setattr(llm,'generate',generate)
    assert v2.ask(record(),0,None)['indicator_ids']==['action']
    assert len(calls)==2


def test_final_review_allows_shared_evidence_for_distinct_mapped_indicators(monkeypatch):
    current=record()
    current['question_snapshots'][0]['indicator_ids']=['role','contribution']
    def generate(schema,task,context,config):
        turn=context['turns'][0]
        return v2.EvidenceAssessment(scores=[{'indicator_id':key,'raw_score':3,'reason':'对应指标依据',
            'evidence':[{'turn_id':turn['id'],'quote':turn['answer']}]} for key in ['role','contribution']])
    monkeypatch.setattr(llm,'generate',generate)
    result=v2.final_assessment(current,None)
    assert sum(x['status']=='evaluated' for x in result['indicators'])==2
