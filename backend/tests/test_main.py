import io
import json
import pytest
import pymupdf
from docx import Document
from fastapi.testclient import TestClient
from app.main import create_app
from app.modules.interviews import adaptive as adaptive_interview
from app.modules.matching import legacy as analysis
from app.integrations import llm
from app.database import User

@pytest.fixture()
def app(tmp_path):
    return create_app(f"sqlite:///{(tmp_path / 'test.db').as_posix()}", tmp_path / 'files')

@pytest.fixture()
def client(app):
    with TestClient(app) as client:
        yield client

def register(client, email='student@example.com'):
    response = client.post('/api/v1/auth/register', json={'email': email, 'password': 'test-password-123', 'name': '测试同学'})
    assert response.status_code == 201, response.text
    return response.json()

def make_admin(client, email='student@example.com'):
    with client.app.state.sessions() as session:
        user = session.query(User).filter_by(email=email).one()
        user.is_admin = True
        session.commit()

def catalog_admin(client):
    admin = TestClient(client.app)
    register(admin, 'catalog-admin')
    make_admin(admin, 'catalog-admin')
    return admin


@pytest.fixture()
def signed(client):
    register(client)
    return client

def inputs(client):
    resume = client.post('/api/v1/resumes/text', json={'name': '求职简历', 'text': 'SQL\n通过数据分析完成课程项目，验证结果。'}).json()
    draft = resume['versions'][0]
    version = client.patch('/api/v1/resume-versions/' + draft['id'], json={'name': '求职简历', 'text': draft['text']}).json()
    job = client.post('/api/v1/jobs', json={'title': '数据分析岗', 'company': '示例公司', 'description': 'SQL；用户访谈', 'confirmed': True}).json()
    return resume, version, job

def match(client, version, job, mode='rules'):
    response = client.post('/api/v1/matches', json={'resume_version_id': version['id'], 'job_id': job['id'], 'mode': mode})
    assert response.status_code == 201, response.text
    return response.json()

def test_auth_and_empty_workspace(client):
    assert client.get('/api/v1/health').json()['status'] == 'ok'
    assert client.get('/api/v1/resumes').status_code == 401
    register(client)
    assert client.get('/api/v1/auth/me').json()['name'] == '测试同学'
    assert client.get('/api/v1/resumes').json() == []
    assert client.post('/api/v1/auth/logout').status_code == 204
    assert client.get('/api/v1/auth/me').status_code == 401
    assert client.post('/api/v1/auth/login', json={'email': 'student@example.com', 'password': 'test-password-123'}).status_code == 200

def test_independent_workspaces(signed):
    resume, version, job = inputs(signed)
    report = match(signed, version, job)
    signed.post('/api/v1/auth/logout')
    register(signed, 'other@example.com')
    for path in ['resumes', 'jobs', 'reports', 'interviews']:
        assert signed.get('/api/v1/' + path).json() == []
    assert signed.get('/api/v1/matches/' + report['id']).status_code == 404
    assert signed.get('/api/v1/resumes/' + resume['id'] + '/versions').status_code == 404

def test_upload_auto_saves_usable_first_version_and_later_edits_are_immutable(signed):
    response = signed.post('/api/v1/resumes', files={'file': ('resume.txt', 'SQL\n参与课程项目'.encode(), 'text/plain')}, data={'name': '原始简历'})
    assert response.status_code == 201
    resume = response.json()
    original, = resume['versions']
    assert resume['name'] == '原始简历'
    assert original['text'] == 'SQL\n参与课程项目'
    assert original['status'] == 'confirmed' and original['auto_saved'] is True
    assert original['number'] == 1 and signed.get('/api/v1/resumes').json() == [resume]
    job = signed.post('/api/v1/jobs', json={'title': '数据分析岗', 'description': 'SQL', 'confirmed': True, 'requirements': [
        {'label': 'SQL', 'category': 'skill', 'required': True, 'source': 'SQL'},
    ]}).json()
    report = match(signed, original, job)
    assert report['resume_version_id'] == original['id'] and report['items'][0]['status'] == '满足'
    v = signed.patch('/api/v1/resume-versions/' + original['id'], json={'name': '确认版', 'text': 'SQL\n已核对的课程项目'}).json()
    assert v['id'] != original['id'] and v['number'] == 2
    assert not v.get('auto_saved')
    old = next(x for x in signed.get('/api/v1/resumes/' + resume['id'] + '/versions').json() if x['id'] == original['id'])
    assert old == original
    assert signed.get('/api/v1/resumes/' + resume['id'] + '/file').content == 'SQL\n参与课程项目'.encode()

def test_upload_progress_reports_completed_steps_and_saved_result(signed):
    raw = '参与 SQL 课程项目'.encode()
    with signed.stream('POST', '/api/v1/resumes', headers={'Accept': 'application/x-ndjson'}, files={'file': ('resume.txt', raw, 'text/plain')}) as response:
        assert response.status_code == 200
        assert response.headers['content-type'] == 'application/x-ndjson'
        received, extracted, structured, saved = map(json.loads, response.iter_lines())
    assert [received, extracted, structured] == [{'progress': 25}, {'progress': 50}, {'progress': 75}]
    assert saved['progress'] == 100
    assert saved['resume']['versions'][0]['auto_saved'] is True
    assert signed.get('/api/v1/resumes').json() == [saved['resume']]
    assert signed.get('/api/v1/resumes/' + saved['resume']['id'] + '/file').content == raw


def test_upload_progress_reports_extraction_failure_without_saving(signed, tmp_path):
    with signed.stream('POST', '/api/v1/resumes', headers={'Accept': 'application/x-ndjson'}, files={'file': ('empty.txt', b'   ', 'text/plain')}) as response:
        received, error = map(json.loads, response.iter_lines())
    assert received == {'progress': 25}
    assert '未提取到文字' in error['detail'] and 'progress' not in error
    assert signed.get('/api/v1/resumes').json() == []
    assert list((tmp_path / 'files').iterdir()) == []

@pytest.mark.parametrize('kind', ['pdf', 'docx'])
def test_real_document_extraction(signed, kind):
    if kind == 'pdf':
        doc = pymupdf.open(); page = doc.new_page(); page.insert_text((72, 72), 'SQL analysis project')
        data = doc.tobytes(); doc.close(); mime = 'application/pdf'
    else:
        doc = Document(); doc.add_paragraph('SQL analysis project'); table = doc.add_table(rows=1, cols=1); table.cell(0, 0).text = 'Project evidence'
        stream = io.BytesIO(); doc.save(stream); data = stream.getvalue(); mime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    result = signed.post('/api/v1/resumes', files={'file': (f'resume.{kind}', data, mime)}).json()['versions'][0]
    assert 'SQL analysis project' in result['text']
    if kind == 'docx':
        assert 'Project evidence' in result['text']
    assert result['status'] == 'confirmed' and result['auto_saved'] is True

def test_blank_pdf_is_not_saved(signed, tmp_path):
    doc = pymupdf.open(); doc.new_page(); data = doc.tobytes(); doc.close()
    response = signed.post('/api/v1/resumes', files={'file': ('scan.pdf', data, 'application/pdf')})
    assert response.status_code == 422
    assert '手动录入' in response.json()['detail']
    assert signed.get('/api/v1/resumes').json() == []
    assert list((tmp_path / 'files').iterdir()) == []


def test_failed_reparse_keeps_existing_resume(signed, monkeypatch):
    resume = signed.post('/api/v1/resumes', files={'file': ('resume.txt', b'Java project', 'text/plain')}).json()
    before = signed.get('/api/v1/resumes').json()
    from app.integrations import documents
    from app.modules.resumes import structuring as smart_resume
    monkeypatch.setattr(documents, 'extract_detail', lambda *args: {'text': '', 'error': '识别失败', 'pages': []})
    monkeypatch.setattr(smart_resume, 'structure', lambda *args: pytest.fail('失败时不应调用 AI'))
    response = signed.post('/api/v1/resumes/' + resume['id'] + '/reparse')
    assert response.status_code == 422
    assert response.json()['detail'] == '识别失败'
    assert signed.get('/api/v1/resumes').json() == before
    assert signed.get('/api/v1/resumes/' + resume['id'] + '/file').content == b'Java project'
    response = signed.post('/api/v1/resumes', files={'file': ('resume.txt', b'Java project', 'text/plain')})
    assert response.status_code == 422
    assert signed.get('/api/v1/resumes').json() == before

def test_confirmation_required_and_job_edit(signed):
    resume, version, job = inputs(signed)
    payload = {'resume_version_id': resume['versions'][0]['id'], 'job_id': job['id']}
    assert signed.post('/api/v1/matches', json=payload).status_code == 409
    edit = {k: job[k] for k in ['title', 'description', 'requirements', 'revision']}
    edit['requirements'] = edit['requirements'][:1]
    edit['confirmed'] = True
    updated = signed.patch('/api/v1/jobs/' + job['id'], json=edit).json()
    assert len(updated['requirements']) == 1
    assert updated['revision'] == 2
    assert signed.patch('/api/v1/jobs/' + job['id'], json=edit).status_code == 409
    assert match(signed, version, updated)['score'] == 100

def test_interview_can_use_selected_unconfirmed_resume_and_job(signed, monkeypatch):
    resume = signed.post('/api/v1/resumes/text', json={
        'name': '待确认简历', 'text': 'Java 项目：使用 SQL 完成数据分析。',
    }).json()
    job = signed.post('/api/v1/jobs', json={
        'title': 'Java 工程师', 'company': '测试企业', 'description': '使用 Java 和 SQL 开发。',
    }).json()
    assert resume['versions'][0]['status'] == 'needs_confirmation'
    assert job['status'] == 'needs_confirmation'
    monkeypatch.setattr(llm, 'resolve', lambda selection=None, required=True:
                        llm.ModelConfig('deepseek', 'test-model', 'http://127.0.0.1:1', 'test-key'))
    monkeypatch.setattr(llm, 'generate', lambda schema, *args, **kwargs: schema(adaptations=[], focus=['经历']))
    response = signed.post('/api/v1/interviews', json={
        'resume_version_id': resume['versions'][0]['id'], 'job_id': job['id'], 'mode': 'model',
    })
    assert response.status_code == 201, response.text
    assert response.json()['resume_snapshot']['status'] == 'needs_confirmation'
    assert response.json()['job_snapshot']['status'] == 'needs_confirmation'

def test_report_evidence_scoring_snapshots_and_export(signed):
    _, version, job = inputs(signed)
    report = match(signed, version, job)
    assert report['score'] == 50
    assert report['coverage'] == 50
    assert [x['status'] for x in report['items']] == ['满足', '信息不足']
    assert report['items'][0]['resume_evidence'] in version['text']
    assert report['items'][1]['resume_evidence'] == ''
    assert report['dimensions'] == {'skill': 50}
    assert signed.post('/api/v1/diagnoses', params={'report_id': report['id']}).json()['rewrite_draft'] == 'SQL'
    signed.patch('/api/v1/resume-versions/' + version['id'], json={'name': '新名称', 'text': '用户访谈'})
    edit = {k: job[k] for k in ['title', 'description', 'requirements', 'revision']}; edit.update(title='变更后的岗位', confirmed=True)
    signed.patch('/api/v1/jobs/' + job['id'], json=edit)
    assert signed.get('/api/v1/matches/' + report['id']).json() == report
    exported = signed.get('/api/v1/reports/' + report['id'] + '/export')
    assert exported.json() == report
    assert 'attachment' in exported.headers['content-disposition']

def test_interview_dynamic_followup_completion_and_restore(signed):
    _, version, job = inputs(signed)
    session = signed.post('/api/v1/interviews', json={'resume_version_id': version['id'], 'job_id': job['id']}).json()
    iid = session['id']
    first = signed.post(f'/api/v1/interviews/{iid}/answers', json={'answer': '我做过课程项目', 'question_index': 0})
    assert first.status_code == 200
    assert len(first.json()['questions']) == 4
    assert first.json()['turns'][0]['feedback']['score'] == 0
    assert signed.get(f'/api/v1/interviews/{iid}').json() == first.json()
    for index in range(1, 4):
        session = signed.post(f'/api/v1/interviews/{iid}/answers', json={'answer': '目标是改进体验，通过分析数据验证结果。', 'question_index': index}).json()
    assert session['status'] == 'completed'
    assert len(session['turns']) == 4
    assert session['summary']['average'] == 75
    assert signed.post(f'/api/v1/interviews/{iid}/answers', json={'answer': '补充内容', 'question_index': 4}).status_code == 409
    assert signed.get(f'/api/v1/interviews/{iid}/export').json() == session


@pytest.fixture()
def legacy_model(monkeypatch):
    """Exercise stored V1 behavior without requesting the new V2 planner."""
    from app.modules.interviews import engine as interview_v2
    def prepare(job, resume, minutes, config):
        first = adaptive_interview.question(job, resume, [], minutes * 60, config)
        return {'scoring_version': adaptive_interview.SCORING_VERSION,
                'question_snapshots': [first.model_dump()], 'prompt_version': adaptive_interview.PROMPT_VERSION}
    monkeypatch.setattr(interview_v2, 'prepare', prepare)


def test_ai_interview_adapts_hides_feedback_and_restores(signed, monkeypatch, legacy_model):
    _, version, job = inputs(signed)
    config = llm.ModelConfig('deepseek', 'test-model', 'http://127.0.0.1:1', 'test-key')
    monkeypatch.setattr(llm, 'resolve', lambda selection=None, required=True: config)
    decisions = []
    prompts = []

    def fake_generate(schema, task, context, model_config=None):
        if schema is adaptive_interview.QuestionDecision:
            decisions.append(context)
            prompts.append(task)
            if not context['recent_turns']:
                return schema(action='ask', question='请介绍 SQL 项目。', module='简历经历深挖', topic='SQL 项目')
            if len(context['recent_turns']) >= 3:
                return schema(action='finish')
            return schema(action='ask', question='请介绍另一个项目。' if context['must_switch_topic'] else '你如何验证 SQL 效果？',
                          module='简历经历深挖',
                          topic='其他项目' if context['must_switch_topic'] else 'SQL 项目')
        if schema is adaptive_interview.Assessment:
            score = 0 if context['answer'] == '不知道' else 4
            return schema(clarity=score, method=score, result=score, evidence=context['answer'], suggestion='补充真实经历')
        if schema is adaptive_interview.CoachReview:
            return schema(strengths=['项目回答较具体'], improvements=['补充验证过程'], suggestions=['用真实数据复盘'])
        raise AssertionError(schema)

    monkeypatch.setattr(llm, 'generate', fake_generate)
    started = signed.post('/api/v1/interviews', json={'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model', 'target_minutes': 5})
    assert started.status_code == 201, started.text
    state = started.json()
    iid = state['id']
    assert state['interview_version'] == 'adaptive-v1'
    assert state['questions'] == ['请介绍 SQL 项目。']
    assert state['modules'] == ['简历经历深挖']
    assert state['target_minutes'] == 5
    for index, (answer, seconds) in enumerate([('不知道', 60), ('不知道', 60), ('我使用 SQL 验证结果', 180)]):
        response = signed.post(f'/api/v1/interviews/{iid}/answers', json={'question_index': index, 'answer': answer, 'active_seconds': seconds})
        assert response.status_code == 200, response.text
        state = response.json()
        if index < 2:
            assert state['status'] == 'active'
            assert all('feedback' not in turn and 'weight' not in turn for turn in state['turns'])
            assert signed.get(f'/api/v1/interviews/{iid}').json() == state
            assert signed.get(f'/api/v1/interviews/{iid}/export').json() == state
    assert decisions[2]['must_switch_topic'] is True
    assert 'remaining_seconds' not in decisions[3]
    assert state['status'] == 'completed'
    assert state['topics'] == ['SQL 项目', 'SQL 项目', '其他项目']
    assert state['modules'] == ['简历经历深挖'] * 3
    assert state['turns'][0]['module'] == '简历经历深挖'
    assert '面试重心放在简历经历深挖和岗位专业能力' in prompts[0]
    assert '首题属于自我介绍与求职动机' in prompts[0]
    assert state['turns'][1]['weight'] == 1.5
    assert state['elapsed_seconds'] == 300
    assert state['summary']['average'] == 29
    assert state['summary']['grade'] == '建议重点练习'
    assert state['summary']['early_end'] is False
    assert signed.post(f'/api/v1/interviews/{iid}/answers', json={'question_index': 3, 'answer': '再答一次'}).status_code == 409
    assert signed.get(f'/api/v1/interviews/{iid}').json() == state


def test_ai_interview_can_extend_and_finish_early_without_unanswered_scores(signed, monkeypatch, legacy_model):
    _, version, job = inputs(signed)
    config = llm.ModelConfig('deepseek', 'test-model', 'http://127.0.0.1:1', 'test-key')
    monkeypatch.setattr(llm, 'resolve', lambda selection=None, required=True: config)

    def fake_generate(schema, task, context, model_config=None):
        if schema is adaptive_interview.QuestionDecision:
            return schema(action='ask', question='请介绍你的项目。', topic='项目经历')
        if schema is adaptive_interview.Assessment:
            return schema(clarity=3, method=2, result=2, evidence=context['answer'], suggestion='补充结果', resume_gap_note='简历未找到该经历，请确认')
        if schema is adaptive_interview.CoachReview:
            assert len(context['turns']) == 1
            return schema(strengths=[], improvements=['需要细节'], suggestions=['补充真实结果'])
        raise AssertionError(schema)

    monkeypatch.setattr(llm, 'generate', fake_generate)
    state = signed.post('/api/v1/interviews', json={'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model', 'target_minutes': 15}).json()
    iid = state['id']
    extension = signed.post(f'/api/v1/interviews/{iid}/extend', json={'question_index': 0, 'minutes': 10, 'active_seconds': 30})
    assert extension.status_code == 200
    assert extension.json()['target_minutes'] == 25
    assert extension.json()['elapsed_seconds'] == 30
    answered = signed.post(f'/api/v1/interviews/{iid}/answers', json={'question_index': 0, 'answer': '我做过真实项目', 'active_seconds': 40}).json()
    assert answered['status'] == 'active'
    assert 'resume_gap_note' not in answered['turns'][0]
    ended = signed.post(f'/api/v1/interviews/{iid}/finish', json={'question_index': 1, 'active_seconds': 5})
    assert ended.status_code == 200
    result = ended.json()
    assert result['status'] == 'completed'
    assert result['summary']['early_end'] is True
    assert len(result['turns']) == 1
    assert result['turns'][0]['feedback']['resume_gap_note']
    assert signed.post(f'/api/v1/interviews/{iid}/finish', json={'question_index': 1}).status_code == 409


def test_ai_interview_target_time_does_not_force_completion(signed, monkeypatch, legacy_model):
    _, version, job = inputs(signed)
    monkeypatch.setattr(llm, 'resolve', lambda selection=None, required=True:
                        llm.ModelConfig('deepseek', 'test-model', 'http://127.0.0.1:1', 'test-key'))
    decisions = []

    def fake_generate(schema, task, context, model_config=None):
        if schema is adaptive_interview.QuestionDecision:
            decisions.append(context)
            return schema(action='ask', question='请进一步说明项目成果。', topic='项目成果')
        if schema is adaptive_interview.Assessment:
            return schema(clarity=3, method=2, result=2, evidence=context['answer'], suggestion='补充结果')
        if schema is adaptive_interview.CoachReview:
            return schema(strengths=[], improvements=[], suggestions=[])
        raise AssertionError(schema)

    monkeypatch.setattr(llm, 'generate', fake_generate)
    started = signed.post('/api/v1/interviews', json={
        'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model', 'target_minutes': 5,
    }).json()
    response = signed.post(f"/api/v1/interviews/{started['id']}/answers", json={
        'question_index': 0, 'answer': '完成了项目分析', 'active_seconds': 300,
    })
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'active'
    assert response.json()['question_index'] == 1
    assert 'remaining_seconds' not in decisions[-1]

def test_database_and_login_survive_restart(tmp_path):
    url = f"sqlite:///{(tmp_path / 'persistent.db').as_posix()}"
    storage = tmp_path / 'files'
    with TestClient(create_app(url, storage)) as first:
        register(first)
        _, version, job = inputs(first)
        report = match(first, version, job)
        cookies = dict(first.cookies)
    with TestClient(create_app(url, storage)) as second:
        second.cookies.update(cookies)
        assert second.get('/api/v1/auth/me').status_code == 200
        assert second.get('/api/v1/reports').json()[0] == report
        assert len(second.get('/api/v1/resumes').json()[0]['versions']) == 2

def test_deletion_removes_file_and_derived_records(signed, tmp_path):
    r = signed.post('/api/v1/resumes', files={'file': ('resume.txt', b'SQL', 'text/plain')}).json()
    v = signed.patch('/api/v1/resume-versions/' + r['versions'][0]['id'], json={'name': '确认简历', 'text': 'SQL'}).json()
    j = signed.post('/api/v1/jobs', json={'title': '分析', 'description': 'SQL', 'confirmed': True}).json()
    match(signed, v, j)
    signed.post('/api/v1/interviews', json={'resume_version_id': v['id'], 'job_id': j['id']})
    assert list((tmp_path / 'files').iterdir())
    assert signed.delete('/api/v1/resumes/' + r['id']).status_code == 204
    assert signed.get('/api/v1/reports').json() == []
    assert signed.get('/api/v1/interviews').json() == []
    assert not list((tmp_path / 'files').iterdir())
    assert signed.delete('/api/v1/auth/account').status_code == 204
    assert signed.get('/api/v1/auth/me').status_code == 401

def test_unconfigured_model_is_explicit(signed, monkeypatch):
    monkeypatch.delenv('OLLAMA_MODEL', raising=False)
    _, version, job = inputs(signed)
    response = signed.post('/api/v1/matches', json={'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model'})
    assert response.status_code == 503
    assert signed.get('/api/v1/reports').json() == []

def test_admin_shared_job_publish_and_recommendation_snapshot(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    register(client)
    admin = catalog_admin(client)
    assert admin.get('/api/v1/auth/me').json()['is_admin'] is True
    resume = client.post('/api/v1/resumes/text', json={'name': '工程简历', 'text': 'Python\n构建数据分析课程项目'}).json()
    version = client.patch('/api/v1/resume-versions/' + resume['versions'][0]['id'], json={'name': '工程简历', 'text': resume['versions'][0]['text']}).json()
    data = {'title': 'Python 实习生', 'company': '郑州示例公司', 'location': '郑州', 'salary': '', 'category': 'internship', 'description': 'Python；课程项目经验', 'education': '', 'major': '', 'source_url': 'https://careers.example.com/jobs/123', 'status': 'needs_review'}
    created = admin.post('/api/v1/admin/jobs', json=data)
    assert created.status_code == 201, created.text
    job = created.json()
    assert client.get('/api/v1/shared-jobs').json() == []
    published = admin.patch('/api/v1/admin/jobs/' + job['id'], json={**job, 'status': 'published'})
    assert published.status_code == 200, published.text
    assert published.json()['review_method'] == 'manual'
    assert published.json()['reviewed_at']
    assert published.json()['source_key'] == job['source_key']
    assert [j['id'] for j in client.get('/api/v1/shared-jobs?category=internship&location=郑州').json()] == [job['id']]
    recommendation = client.post('/api/v1/recommendations', json={'resume_version_id': version['id'], 'location': '郑州', 'category': 'internship'})
    assert recommendation.status_code == 201, recommendation.text
    snapshot = recommendation.json()
    assert snapshot['jobs'][0]['job']['id'] == job['id']
    assert snapshot['jobs'][0]['priority_score'] > 0
    assert '不代表录用概率' in snapshot['note']
    admin.patch('/api/v1/admin/jobs/' + job['id'], json={**published.json(), 'title': '修改后的标题'})
    assert client.get('/api/v1/recommendations/' + snapshot['id']).json() == snapshot
    assert admin.post('/api/v1/admin/jobs', json={**data, 'source_url': 'javascript:alert(1)'}).status_code == 422

def test_admin_routes_are_forbidden_for_regular_students(signed):
    assert signed.get('/api/v1/auth/me').json()['is_admin'] is False
    assert signed.get('/api/v1/admin/jobs').status_code == 403
    assert signed.post('/api/v1/admin/zzu/sync').status_code == 403

def test_zzu_jobs_are_visible_by_default_and_can_be_disabled(client, monkeypatch):
    monkeypatch.setenv('SHARED_JOBS_ENABLED', 'true')
    monkeypatch.delenv('ZZU_PUBLICATION_ENABLED', raising=False)
    register(client)
    make_admin(client)
    created = client.post('/api/v1/admin/jobs', json={'title': '开发实习生', 'company': '郑大测试公司', 'location': '郑州', 'salary': '', 'category': 'internship', 'description': 'Python', 'education': '', 'major': '', 'source_url': 'https://job.zzu.edu.cn/job/view/id/1', 'status': 'needs_review'}).json()
    response = client.patch('/api/v1/admin/jobs/' + created['id'], json={**created, 'status': 'published'})
    assert response.status_code == 200
    client.post('/api/v1/auth/logout')
    register(client, 'catalog-viewer')
    assert [job['id'] for job in client.get('/api/v1/shared-jobs').json()] == [created['id']]
    monkeypatch.setenv('ZZU_PUBLICATION_ENABLED', 'false')
    assert client.get('/api/v1/shared-jobs').json() == []

def test_student_recommendations_are_enabled_by_default(signed):
    assert signed.get('/api/v1/config').json()['shared_jobs_enabled'] is True
    assert signed.get('/api/v1/shared-jobs').json() == []
    resume = signed.post('/api/v1/resumes/text', json={'name': '求职简历', 'text': 'Python 项目经历'}).json()
    version = signed.patch(f"/api/v1/resume-versions/{resume['versions'][0]['id']}", json={'name': '已确认简历', 'text': 'Python 项目经历'}).json()
    response = signed.post('/api/v1/recommendations', json={'resume_version_id': version['id']})
    assert response.status_code == 201 and response.json()['jobs'] == []

def test_zzu_sync_is_bounded_deduplicated_and_keeps_obfuscated_description(client, monkeypatch):
    register(client)
    make_admin(client)
    sample = {'source': '郑州大学就业网', 'source_key': 'zzu:1', 'source_job_id': '1', 'source_url': 'https://job.zzu.edu.cn/job/view/id/1', 'title': '实习生', 'company': '测试公司', 'location': '郑州', 'salary': '', 'category': 'internship', 'published_at': '', 'description': '原始 JD', 'education': '', 'major': '', 'collected_at': None, 'last_checked_at': None, 'active': True, 'status': 'needs_review', 'description_quality': 'obfuscated', 'list_text': ''}
    monkeypatch.setattr('app.sources.zzu.collect', lambda limit_per_category: [sample])
    response = client.post('/api/v1/admin/zzu/sync?limit_per_category=1')
    assert response.status_code == 202
    run = client.get('/api/v1/admin/sync-runs/' + response.json()['id']).json()
    assert run['status'] == 'completed' and run['result']['added'] == 1
    first = client.get('/api/v1/admin/jobs').json()[0]
    assert first['id']
    assert client.patch('/api/v1/admin/jobs/' + first['id'], json=first).status_code == 200
    assert first['status'] == 'needs_review'
    changed = {**sample, 'description': '不完整的新版文本'}
    monkeypatch.setattr('app.sources.zzu.collect', lambda limit_per_category: [changed])
    response = client.post('/api/v1/admin/zzu/sync?limit_per_category=1')
    assert response.status_code == 202
    second = client.get('/api/v1/admin/jobs').json()[0]
    assert len(client.get('/api/v1/admin/jobs').json()) == 1
    assert second['description'] == '原始 JD'
    assert second['revision'] > first['revision']

def test_model_contract_and_evidence_grounding(signed, monkeypatch):
    monkeypatch.setenv('OLLAMA_MODEL', 'contract-test-model')
    _, version, job = inputs(signed)
    monkeypatch.setattr(analysis, 'generate', lambda schema, *args: analysis.DiagnosticOutput(suggestions=[], rewrite_quotes=['SQL']) if schema is analysis.DiagnosticOutput else analysis.MatchOutput(items=[
        analysis.Verdict(index=0, status='满足', evidence='SQL', explanation='有技能证据'),
        analysis.Verdict(index=1, status='满足', evidence='未出现在简历中的文字', explanation='无效引用'),
    ]))
    report = match(signed, version, job, 'model')
    assert report['score'] == 50
    assert report['items'][1]['status'] == '信息不足'
    assert report['model'] == 'contract-test-model'

def test_ollama_adapter_uses_schema(monkeypatch):
    monkeypatch.setenv('OLLAMA_MODEL', 'contract-test-model')
    captured = {}
    class FakeClient:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, url, json):
            captured.update(json)
            import httpx
            return httpx.Response(200, json={'message': {'content': '{"questions":["问题1","问题2","问题3"]}'}}, request=httpx.Request('POST', url))
    monkeypatch.setattr(analysis.llm.httpx, 'Client', FakeClient)
    assert len(analysis.generate(analysis.Questions, '生成问题', {}).questions) == 3
    assert captured['format'] == analysis.Questions.model_json_schema()
    assert captured['stream'] is False

def test_weighted_scoring_does_not_reward_unknown():
    items = [{'status': '满足', 'required': True, 'category': 'skill'}, {'status': '部分满足', 'required': False, 'category': 'skill'}, {'status': '信息不足', 'required': True, 'category': 'education'}]
    score, dimensions, coverage = analysis.scores(items)
    assert score == 50 and dimensions == {'education': 0, 'skill': 83} and coverage == 67

def test_reparse_retains_confirmed_version(signed):
    resume = signed.post('/api/v1/resumes', files={'file': ('resume.txt', b'SQL', 'text/plain')}).json()
    confirmed = signed.patch('/api/v1/resume-versions/' + resume['versions'][0]['id'], json={'name': '确认', 'text': 'SQL confirmed'}).json()
    parsed = signed.post('/api/v1/resumes/' + resume['id'] + '/reparse').json()
    assert parsed['status'] == 'needs_confirmation' and parsed['text'] == 'SQL'
    versions = signed.get('/api/v1/resumes/' + resume['id'] + '/versions').json()
    assert len(versions) == 3
    assert next(v for v in versions if v['id'] == confirmed['id']) == confirmed

def test_model_diagnostic_draft_only_contains_source_quotes(monkeypatch):
    report = {'id': 'r', 'engine': 'model', 'resume_snapshot': {'text': 'SQL项目，分析课程体验。'}, 'items': []}
    monkeypatch.setattr(analysis, 'generate', lambda *args: analysis.DiagnosticOutput(suggestions=[analysis.Advice(evidence='SQL项目', advice='说明项目中的个人行动')], rewrite_quotes=['SQL项目', '虚构的结果数字']))
    result = analysis.diagnosis(report)
    assert result['rewrite_draft'] == 'SQL项目'
    assert '依据：SQL项目' in result['suggestions'][0]
    assert result['engine'] == 'model-extractive'

def test_initial_migration_matches_models_and_supports_app(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect
    from pathlib import Path
    backend = Path(__file__).resolve().parents[1]
    url = f"sqlite:///{(tmp_path / 'migrated.db').as_posix()}"
    monkeypatch.setenv('DATABASE_URL', url)
    config = Config(str(backend / 'alembic.ini'))
    command.upgrade(config, 'head')
    engine = create_engine(url)
    assert set(inspect(engine).get_table_names()) == {'users', 'login_sessions', 'resources', 'shared_jobs', 'job_sync_runs', 'job_expectations', 'voice_sessions', 'voice_submissions', 'interview_questions', 'alembic_version', 'admin_audits', 'question_imports', 'question_catalogue_lock', 'matching_artifacts'}
    assert 'is_admin' in {column['name'] for column in inspect(engine).get_columns('users')}
    with TestClient(create_app(url, tmp_path / 'migration-files')) as client:
        register(client)
        _, v, j = inputs(client)
        assert match(client, v, j)['score'] == 50
    engine.dispose()

def test_s3_adapter_contract_with_isolated_synthetic_storage(monkeypatch):
    from botocore.stub import Stubber
    from app.common.storage import S3Store
    monkeypatch.setenv('S3_BUCKET', 'synthetic-test-bucket')
    monkeypatch.setenv('S3_ACCESS_KEY', 'synthetic-test-access')
    monkeypatch.setenv('S3_SECRET_KEY', 'synthetic-test-secret')
    monkeypatch.setenv('S3_ENDPOINT', 'http://127.0.0.1:9000')
    store = S3Store()
    with Stubber(store.client) as stub:
        stub.add_response('put_object', {}, {'Bucket': 'synthetic-test-bucket', 'Key': 'test.txt', 'Body': b'SQL', 'ContentType': 'application/octet-stream'})
        stub.add_response('get_object', {'Body': io.BytesIO(b'SQL')}, {'Bucket': 'synthetic-test-bucket', 'Key': 'test.txt'})
        stub.add_response('delete_object', {}, {'Bucket': 'synthetic-test-bucket', 'Key': 'test.txt'})
        store.put('test.txt', b'SQL')
        assert store.read('test.txt') == b'SQL'
        store.delete('test.txt')
        stub.assert_no_pending_responses()
    response = store.response('test.txt', 'resume.txt')
    assert response.status_code == 307
    assert 'X-Amz-Expires=60' in response.headers['location']

def test_model_service_failure_does_not_save_report(signed, monkeypatch):
    import httpx
    monkeypatch.setenv('OLLAMA_MODEL', 'contract-test-model')
    _, version, job = inputs(signed)
    class UnavailableClient:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, *args, **kwargs): raise httpx.ConnectError('test-only disconnected model')
    monkeypatch.setattr(analysis.llm.httpx, 'Client', UnavailableClient)
    response = signed.post('/api/v1/matches', json={'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model'})
    assert response.status_code == 502
    assert signed.get('/api/v1/reports').json() == []
