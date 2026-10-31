import json
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from test_main import app, client, register, inputs


@pytest.fixture
def deepseek(monkeypatch):
    responses, calls = deque(), []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            calls.append({'path': self.path, 'authorization': self.headers.get('Authorization'), 'body': body})
            status, content, delay, dribble = responses.popleft()
            time.sleep(delay)
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            try:
                encoded = json.dumps(content).encode()
                if dribble:
                    for start in range(0, len(encoded), max(1, len(encoded) // 12)):
                        self.wfile.write(encoded[start:start + max(1, len(encoded) // 12)])
                        self.wfile.flush()
                        time.sleep(.02)
                else:
                    self.wfile.write(encoded)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    monkeypatch.setenv('AI_PROVIDER', 'deepseek')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-only-deepseek-key')
    monkeypatch.setenv('DEEPSEEK_MODEL', 'contract-model-a')
    monkeypatch.setenv('DEEPSEEK_BASE_URL', f'http://127.0.0.1:{server.server_port}')

    def respond(value, status=200, finish='stop', raw=False, delay=0, dribble=False):
        responses.append((status, {'choices': [{'finish_reason': finish, 'message': {'content': value if raw else json.dumps(value, ensure_ascii=False)}}]} if status == 200 else value, delay, dribble))

    yield respond, calls
    server.shutdown()
    server.server_close()
    worker.join(timeout=2)


def test_deepseek_matching_and_diagnosis_share_a_real_http_client(client, deepseek):
    respond, calls = deepseek
    register(client)
    _, version, job = inputs(client)
    respond({'items': [
        {'index': 0, 'status': '满足', 'evidence': 'SQL', 'explanation': '原文包含技能'},
        {'index': 1, 'status': '信息不足', 'evidence': '', 'explanation': '未提及用户访谈'},
    ]})
    respond({'suggestions': [{'evidence': 'SQL', 'advice': '补充真实项目细节'}], 'rewrite_quotes': ['SQL']})
    response = client.post('/api/v1/matches', json={'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model'})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report['provider'] == 'deepseek' and report['model'] == 'contract-model-a'
    assert report['score'] == 50 and report['diagnosis']['rewrite_draft'] == 'SQL'
    assert len(calls) == 2
    for call in calls:
        assert call['path'] == '/chat/completions'
        assert call['authorization'] == 'Bearer test-only-deepseek-key'
        assert call['body']['response_format'] == {'type': 'json_object'}
        assert call['body']['stream'] is False
        assert 'json' in call['body']['messages'][0]['content'].lower()
    config = client.get('/api/v1/config').json()
    assert config['model_configured'] is True and config['provider'] == 'deepseek'
    assert 'test-only-deepseek-key' not in response.text + json.dumps(config)


def test_interview_keeps_its_model_and_failed_feedback_does_not_advance(client, deepseek, monkeypatch):
    respond, calls = deepseek
    register(client)
    _, version, job = inputs(client)
    respond({'questions': ['项目目标是什么？', '采用了什么方法？', '如何验证结果？']})
    started = client.post('/api/v1/interviews', json={'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model'})
    assert started.status_code == 201, started.text
    interview = started.json()
    monkeypatch.setenv('DEEPSEEK_MODEL', 'different-model-for-new-sessions')
    respond({'error': {'message': 'test-only-deepseek-key should never be echoed'}}, status=429)
    endpoint = '/api/v1/interviews/' + interview['id'] + '/answers'
    answer = {'answer': '通过SQL分析验证结果。', 'question_index': 0}
    failed = client.post(endpoint, json=answer)
    assert failed.status_code == 429, failed.text
    assert 'test-only-deepseek-key' not in failed.text
    unchanged = client.get('/api/v1/interviews/' + interview['id']).json()
    assert unchanged['question_index'] == 0 and unchanged['turns'] == []
    respond({'clarity': 4, 'method': 4, 'result': 4, 'evidence': '通过SQL分析', 'suggestion': '继续说明验证过程', 'followup': '如何验证？'})
    saved = client.post(endpoint, json=answer)
    assert saved.status_code == 200, saved.text
    assert saved.json()['question_index'] == 1
    assert {call['body']['model'] for call in calls} == {'contract-model-a'}


def extraction(source):
    education = '2020.09-2024.06 郑州大学 软件工程 本科'
    intent = '求职意向：Java工程师，郑州，期望月薪：8000元'
    return {'personal': {
        'name': {'value': '张华', 'quote': '张华'},
        'email': {'value': 'zhang@example.com', 'quote': 'zhang@example.com'},
        'phone': {'value': '13811111111', 'quote': '张华'},
    }, 'records': [
        {'section': 'education', 'source': education, 'fields': {key: {'value': value, 'quote': education} for key, value in {'organization': '郑州大学', 'major': '软件工程', 'degree': '本科', 'start': '2020.09', 'end': '2024.06'}.items()}},
        {'section': 'projects', 'source': '项目：数据整理\n使用 SQL 清洗数据', 'fields': {'title': {'value': '数据整理', 'quote': '项目：数据整理'}, 'description': {'value': '使用 SQL 清洗数据', 'quote': '使用 SQL 清洗数据'}}},
    ], 'expectations': [{'source': intent, 'positions': [{'value': 'Java工程师', 'quote': intent}], 'locations': [{'value': '郑州', 'quote': intent}], 'min_salary': {'value': '8000', 'quote': '期望月薪：8000元'}}]}


SOURCE = '张华\nzhang@example.com\n2020.09-2024.06 郑州大学 软件工程 本科\n教育附注：成绩优秀\n求职意向：Java工程师，郑州，期望月薪：8000元\n项目：数据整理\n使用 SQL 清洗数据\n未识别备注需要保留'


def test_upload_semantically_fills_grounded_sections_and_keeps_unassigned_text(client, deepseek):
    respond, calls = deepseek
    register(client)
    respond(extraction(SOURCE))
    response = client.post('/api/v1/resumes', files={'file': ('unlabelled.txt', SOURCE.encode(), 'text/plain')})
    assert response.status_code == 201, response.text
    draft = response.json()['versions'][0]
    assert draft['ai_status']['status'] == 'success'
    assert draft['content']['personal']['name'] == '张华'
    assert draft['content']['personal']['email'] == 'zhang@example.com'
    assert draft['content']['personal']['phone'] == ''
    assert draft['content']['education'][0]['organization'] == '郑州大学'
    assert '教育附注：成绩优秀' in draft['content']['other']
    assert '未识别备注需要保留' in draft['content']['other']
    assert 'zhang@example.com' not in draft['content']['other']
    assert draft['suggested_expectations'][0]['positions'] == ['role:v1:java']
    assert draft['suggested_expectations'][0]['min_salary'] == 8000
    assert client.get('/api/v1/job-expectations').json() == []
    draft['content']['projects'] = []
    confirmed = client.patch('/api/v1/resume-versions/' + draft['id'], json={'name': '确认', 'content': draft['content']})
    assert confirmed.status_code == 201, confirmed.text
    assert 'SQL' not in confirmed.json()['text']
    assert confirmed.json()['source_text'] == SOURCE
    assert len(calls) == 1  # confirmation is not another paid extraction


def test_retry_extracts_owned_source_without_persisting_a_version_or_preferences(client, deepseek):
    respond, calls = deepseek
    register(client)
    draft = client.post('/api/v1/resumes/text', json={'name': '待核对', 'text': SOURCE}).json()['versions'][0]
    respond(extraction(SOURCE))
    result = client.post('/api/v1/resume-versions/' + draft['id'] + '/autofill')
    assert result.status_code == 200, result.text
    assert result.json()['content']['personal']['name'] == '张华'
    assert client.get('/api/v1/resumes').json()[0]['versions'] == [draft]
    assert client.get('/api/v1/job-expectations').json() == []
    from fastapi.testclient import TestClient
    other = TestClient(client.app)
    register(other, 'other-ai-owner')
    assert other.post('/api/v1/resume-versions/' + draft['id'] + '/autofill').status_code == 404
    assert len(calls) == 1


@pytest.mark.parametrize('status,raw,finish,expected', [
    (401, False, 'stop', 'authentication'), (403, False, 'stop', 'authentication'),
    (402, False, 'stop', 'quota'), (429, False, 'stop', 'rate_limited'),
    (500, False, 'stop', 'upstream'), (200, True, 'stop', 'empty_output'),
    (200, False, 'length', 'incomplete_output'),
])
def test_upload_keeps_source_when_deepseek_cannot_fill(client, deepseek, status, raw, finish, expected):
    respond, _ = deepseek
    register(client)
    respond('   ' if raw else {'error': 'test-only-deepseek-key'}, status=status, finish=finish, raw=raw)
    response = client.post('/api/v1/resumes', files={'file': ('fallback.txt', '姓名：李明\n真实内容'.encode(), 'text/plain')})
    assert response.status_code == 201, response.text
    resume = response.json()
    draft = resume['versions'][0]
    assert draft['ai_status']['status'] == 'fallback' and draft['ai_status']['code'] == expected
    assert draft['content']['personal']['name'] == '李明'
    assert draft['source_text'] == '姓名：李明\n真实内容'
    assert client.get('/api/v1/resumes/' + resume['id'] + '/file').content == '姓名：李明\n真实内容'.encode()
    assert 'test-only-deepseek-key' not in response.text


def test_timeout_and_invalid_json_do_not_save_an_ai_report(client, deepseek, monkeypatch):
    respond, _ = deepseek
    register(client)
    _, version, job = inputs(client)
    monkeypatch.setenv('AI_TIMEOUT_SECONDS', '.05')
    respond({}, delay=.15)
    request = {'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model'}
    response = client.post('/api/v1/matches', json=request)
    assert response.status_code == 504 and response.json()['detail']['code'] == 'timeout'
    assert client.get('/api/v1/reports').json() == []
    monkeypatch.setenv('AI_TIMEOUT_SECONDS', '1')
    respond('{broken json', raw=True)
    response = client.post('/api/v1/matches', json=request)
    assert response.status_code == 502 and response.json()['detail']['code'] == 'invalid_output'
    assert client.get('/api/v1/reports').json() == []


def test_confirmed_resume_retains_source_offsets_and_manual_protection(client, deepseek):
    respond, _ = deepseek
    register(client)
    respond(extraction(SOURCE))
    draft = client.post('/api/v1/resumes', files={'file': ('source.txt', SOURCE.encode(), 'text/plain')}).json()['versions'][0]
    draft['content']['personal']['name'] = '人工核对姓名'
    body = {'name': '已核对', 'content': draft['content'], 'source_spans': draft['source_spans'], 'content_evidence': draft['content_evidence'], 'protected_paths': ['personal.name', 'work']}
    response = client.patch('/api/v1/resume-versions/' + draft['id'], json=body)
    assert response.status_code == 201, response.text
    saved = response.json()
    assert saved['source_spans'] == draft['source_spans']
    assert saved['protected_paths'] == ['personal.name', 'work']
    assert client.patch('/api/v1/resume-versions/' + draft['id'], json=body).json()['id'] == saved['id']
    start, end = saved['source_spans']['personal.name']
    assert saved['source_text'][start:end] == '张华'
    assert '人工核对姓名' in saved['text']
    bad = {**body, 'source_spans': {'personal.name': [0, 999999]}}
    assert client.patch('/api/v1/resume-versions/' + draft['id'], json=bad).status_code == 422


def test_total_deadline_also_bounds_a_dribbling_provider(client, deepseek, monkeypatch):
    respond, _ = deepseek
    register(client)
    _, version, job = inputs(client)
    monkeypatch.setenv('AI_TIMEOUT_SECONDS', '.08')
    respond({'items': [
        {'index': 0, 'status': '满足', 'evidence': 'SQL', 'explanation': '有原文'},
        {'index': 1, 'status': '信息不足', 'evidence': '', 'explanation': '未提及'},
    ]}, dribble=True)
    respond({'suggestions': [], 'rewrite_quotes': []})
    response = client.post('/api/v1/matches', json={'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model'})
    assert response.status_code == 504, response.text
    assert client.get('/api/v1/reports').json() == []


def test_historical_annual_salary_is_not_relabelled_as_expected_monthly_salary(client, deepseek):
    respond, _ = deepseek
    register(client)
    source = '求职意向：希望月薪10000元，历史年薪6万元'
    respond({'expectations': [{'source': source, 'min_salary': {'value': '6万', 'quote': '6万元'}}]})
    draft = client.post('/api/v1/resumes', files={'file': ('salary.txt', source.encode(), 'text/plain')}).json()['versions'][0]
    assert not any('min_salary' in item for item in draft['suggested_expectations'])
