"""Independent resume diagnosis stays tied to saved versions and their owners."""
import pytest
from fastapi.testclient import TestClient

from app.integrations import llm
from app.main import create_app
from app.modules.diagnosis.engine import Issue
from app.modules.diagnosis.engine import Output
from app.modules.diagnosis.engine import diagnose


def test_model_explanatory_notes_do_not_reject_valid_diagnosis():
    import json
    data = {'priority': '建议优化', 'category': '行动与结果', 'location': '项目经历',
            'quote': '完成数据清洗', 'reason': '缺少个人行动', 'suggestion': '补充实际步骤',
            'fact_to_confirm': '本人承担的工作', 'priority_note': '建议优先补充',
            'fact_to_confirm_note': '请用户核对'}
    result = Output.model_validate_json(json.dumps({'issues': [data]}))
    assert result.issues[0].quote == '完成数据清洗'
    assert 'priority_note' not in result.model_dump()['issues'][0]
    with pytest.raises(__import__('pydantic').ValidationError):
        Output.model_validate({'issues': [{**data, 'priority': '严重'}]})
    with pytest.raises(__import__('pydantic').ValidationError):
        Output.model_validate({'issues': [{**data, 'unknown_field': 'unexpected'}]})


@pytest.fixture()
def client(tmp_path):
    with TestClient(create_app(f"sqlite:///{(tmp_path / 'diagnosis.db').as_posix()}", tmp_path / 'files')) as client:
        yield client


def register(client, username):
    response = client.post('/api/v1/auth/register', json={'username': username, 'password': 'test-password-123', 'name': username})
    assert response.status_code == 201, response.text


def resume(client, text='项目经历\n项目名称：数据平台\n经历描述：完成数据清洗'):
    response = client.post('/api/v1/resumes/text', json={'name': '测试简历', 'text': text})
    assert response.status_code == 201, response.text
    return response.json()


def test_rules_history_snapshot_and_resume_cascade(client):
    register(client, 'student-one')
    saved = resume(client)
    version = saved['versions'][0]
    body = {'resume_version_id': version['id'], 'mode': 'rules'}
    first = client.post('/api/v1/resume-diagnoses', json=body)
    second = client.post('/api/v1/resume-diagnoses', json=body)
    assert first.status_code == second.status_code == 201
    assert first.json()['id'] == second.json()['id']
    assert first.json()['resume_snapshot']['text'] == version['text']
    assert first.json()['mode'] == 'rules'
    assert len(client.get('/api/v1/resume-diagnoses').json()) == 1
    assert client.delete('/api/v1/resume-diagnoses/' + first.json()['id']).status_code == 204
    assert len(client.get('/api/v1/resume-diagnoses').json()) == 0
    assert client.delete('/api/v1/resumes/' + saved['id']).status_code == 204
    assert client.get('/api/v1/resume-diagnoses').json() == []


def test_blank_resume_is_rejected_without_creating_history(client, monkeypatch):
    register(client, 'student-one')
    saved = resume(client)
    version_id = saved['versions'][0]['id']
    with client.app.state.sessions() as session:
        from app.database import Resource
        row = session.get(Resource, version_id)
        row.payload = {**row.payload, 'text': '', 'parse_error': '扫描件未提取到文字'}
        session.commit()
    monkeypatch.setattr(llm, 'resolve', lambda: pytest.fail('blank resume called model'))
    response = client.post('/api/v1/resume-diagnoses', json={'resume_version_id': version_id, 'mode': 'model'})
    assert response.status_code == 409
    assert '扫描件未提取到文字' in response.json()['detail']
    assert client.get('/api/v1/resume-diagnoses').json() == []


def test_rules_report_only_locatable_explicit_problems():
    version = {'text': '实习经历：数据平台', 'parse_error': '部分页面未识别', 'content': {
        'work': [{'title': '数据平台', 'description': '', 'start': '2025-06', 'end': '2025-05'}],
        'projects': [{'title': '未出现的项目', 'description': '', 'start': '', 'end': ''}],
    }}
    issues = diagnose(version, 'rules')['issues']
    assert [issue['category'] for issue in issues] == ['解析可读性', '行动与结果', '结构']
    assert all(issue['priority'] == '优先处理' for issue in issues)
    assert all(issue['quote'] in version['text'] for issue in issues)


def test_model_invalid_quotes_not_saved_and_valid_quote_kept(client, monkeypatch):
    register(client, 'student-one')
    saved = resume(client)
    version_id = saved['versions'][0]['id']
    monkeypatch.setattr(llm, 'resolve', lambda: llm.ModelConfig('deepseek', 'test', 'https://example.com', 'test'))
    def issue(quote, fact='本人承担的工作'):
        return Issue(priority='建议优化', category='行动与结果', location='项目经历', quote=quote,
                     reason='缺少个人行动', suggestion='补充实际做过的步骤', fact_to_confirm=fact)
    monkeypatch.setattr(llm, 'generate', lambda *args: Output(issues=[issue('并不存在的原文')]))
    payload = {'resume_version_id': version_id, 'mode': 'model'}
    assert client.post('/api/v1/resume-diagnoses', json=payload).status_code == 502
    assert client.get('/api/v1/resume-diagnoses').json() == []
    monkeypatch.setattr(llm, 'generate', lambda *args: Output(issues=[issue('并不存在的原文'), issue('完成数据清洗', ''), issue('完成数据清洗')]))
    response = client.post('/api/v1/resume-diagnoses', json=payload)
    assert response.status_code == 201, response.text
    assert [item['quote'] for item in response.json()['issues']] == ['完成数据清洗']


def test_owner_cannot_read_delete_or_diagnose_other_resume(client):
    register(client, 'student-one')
    saved = resume(client)
    version_id = saved['versions'][0]['id']
    report = client.post('/api/v1/resume-diagnoses', json={'resume_version_id': version_id, 'mode': 'rules'}).json()
    client.post('/api/v1/auth/logout')
    register(client, 'student-two')
    assert client.get('/api/v1/resume-diagnoses').json() == []
    assert client.get('/api/v1/resume-diagnoses/' + report['id']).status_code == 404
    assert client.delete('/api/v1/resume-diagnoses/' + report['id']).status_code == 404
    assert client.post('/api/v1/resume-diagnoses', json={'resume_version_id': version_id, 'mode': 'rules'}).status_code == 404


def test_diagnosis_reuses_unchanged_content_and_recomputes_after_edit(client, monkeypatch):
    register(client, 'reuse-student')
    version = resume(client)['versions'][0]
    calls = []
    def diagnose_saved(saved, mode, config):
        calls.append(saved['text'])
        return {'mode': mode, 'issues': [], 'note': ''}
    monkeypatch.setattr('app.modules.diagnosis.engine.diagnose', diagnose_saved)
    body = {'resume_version_id': version['id'], 'mode': 'rules'}
    first = client.post('/api/v1/resume-diagnoses', json=body).json()
    assert client.post('/api/v1/resume-diagnoses', json=body).json()['id'] == first['id']
    assert len(calls) == 1
    with client.app.state.sessions() as session:
        from app.database import Resource
        row = session.get(Resource, version['id'])
        row.payload = {**row.payload, 'text': row.payload['text'] + '\n新增项目经历'}
        session.commit()
    updated = client.post('/api/v1/resume-diagnoses', json=body).json()
    assert updated['id'] != first['id']
    assert len(calls) == 2
