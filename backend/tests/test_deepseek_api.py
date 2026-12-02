import json
import os
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from test_main import app, client, register, inputs


def test_example_env_never_contains_a_live_deepseek_key():
    example = (Path(__file__).resolve().parents[2] / '.env.example').read_text(encoding='utf-8')
    assert 'DEEPSEEK_API_KEY=' in example.splitlines()


def test_other_service_token_is_rejected_before_a_deepseek_request(monkeypatch):
    from app.integrations import llm

    monkeypatch.setenv('AI_PROVIDER', 'deepseek')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'lsv2_pt_example-only')
    with pytest.raises(llm.ModelError) as error:
        llm.resolve()
    assert error.value.code == 'configuration'
    assert 'lsv2_pt_example-only' not in str(error.value.detail)
    assert llm.public_config()['model_configured'] is False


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

    def respond(value, status=200, finish='stop', raw=False, delay=0, dribble=False, envelope=False):
        responses.append((status, {'choices': [{'finish_reason': finish, 'message': {'content': value if raw else json.dumps(value, ensure_ascii=False)}}]} if status == 200 and not envelope else value, delay, dribble))

    yield respond, calls
    server.shutdown()
    server.server_close()
    worker.join(timeout=2)


def test_external_provider_uses_http_proxy_with_socks_proxy_also_configured(client, deepseek, monkeypatch):
    respond, calls = deepseek
    proxy = os.environ['DEEPSEEK_BASE_URL']
    for key in ['HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy']:
        monkeypatch.setenv(key, proxy)
    for key in ['ALL_PROXY', 'all_proxy']:
        monkeypatch.setenv(key, proxy.replace('http://', 'socks5h://'))
    for key in ['NO_PROXY', 'no_proxy']:
        monkeypatch.setenv(key, '')
    monkeypatch.setenv('DEEPSEEK_BASE_URL', 'http://provider.invalid')
    register(client)
    respond({'personal': {'name': {'value': '张华', 'quote': '张华'}}})
    response = client.post('/api/v1/resumes', files={'file': ('proxy.txt', '张华'.encode(), 'text/plain')})
    assert response.status_code == 201, response.text
    assert response.json()['versions'][0]['ai_status']['status'] == 'success'
    assert calls[0]['path'] == 'http://provider.invalid/chat/completions'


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


def test_interview_keeps_its_model_and_preserves_answer_on_failed_feedback(client, deepseek, monkeypatch):
    from app.modules.interviews.voice import Coordinator
    respond, calls = deepseek
    register(client)
    _, version, job = inputs(client)
    respond({'adaptations': [], 'focus': ['经历']})
    started = client.post('/api/v1/interviews', json={'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model'})
    assert started.status_code == 201, started.text
    interview = started.json()
    monkeypatch.setenv('DEEPSEEK_MODEL', 'different-model-for-new-sessions')
    respond({'error': {'message': 'test-only-deepseek-key should never be echoed'}}, status=429)
    endpoint = '/api/v1/interviews/' + interview['id']
    answer = {'answer': '通过SQL分析验证结果。', 'question_index': 0}
    saved = client.post(endpoint + '/answers', json=answer)
    assert saved.status_code == 200
    worker = Coordinator(client.app.state.sessions)
    worker.work(interview['id'], 'assess')
    failed = client.get(endpoint).json()
    assert failed['question_index'] == 1 and len(failed['turns']) == 1
    assert failed['voice_error'] == 'assess_failed'
    assert 'test-only-deepseek-key' not in json.dumps(failed)
    assert client.post(endpoint + '/answers', json=answer).status_code == 409
    turn = failed['turns'][0]
    respond({'scores': [{'indicator_id': 'introduction', 'raw_score': 3, 'reason': '描述了经历',
                        'evidence': [{'turn_id': turn['id'], 'quote': answer['answer']}]}]})
    assert client.post(endpoint + '/retry').status_code == 200
    worker.work(interview['id'], 'assess')
    reviewed = client.get(endpoint + '/review').json()
    assert reviewed['turns'][0]['assessment_status'] == 'done'
    assert reviewed['summary']['coverage'] == .1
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
    assert draft['status'] == 'confirmed' and draft['auto_saved'] is True
    assert draft['ai_status']['status'] == 'partial'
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


def test_empty_model_extraction_reports_failure_but_keeps_basic_fields(client, deepseek):
    respond, _ = deepseek
    register(client)
    respond({})
    source = '姓名：张华\n未归类备注'
    response = client.post('/api/v1/resumes', files={'file': ('empty-model.txt', source.encode(), 'text/plain')})
    assert response.status_code == 201, response.text
    draft = response.json()['versions'][0]
    assert draft['ai_status']['status'] == 'empty'
    assert draft['ai_status']['code'] == 'no_fields'
    assert draft['content']['personal']['name'] == '张华'
    assert '重试' not in draft['ai_status']['message']


def test_project_description_fragments_stay_with_their_source_project(client, deepseek):
    respond, _ = deepseek
    register(client)
    first = '图像分类项目'
    second = '目标检测项目'
    paragraphs = ['清洗训练数据。', '引入注意力机制。', '验证分类结果。', '训练检测模型。', '整理检测数据集。', '完成模型评估。']
    first_header = '2025.06—2025.09\n' + first
    second_header = '2025.10—2026.05\n' + second
    source = '项目经历\n' + first_header + '\n' + '\n'.join(paragraphs[:3]) + '\n' + second_header + '\n' + '\n'.join(paragraphs[3:])
    def header(title, start, end, quote):
        return {'section': 'projects', 'source': quote, 'fields': {
            key: {'value': value, 'quote': quote} for key, value in {'title': title, 'start': start, 'end': end}.items()
        }}
    def fragment(value):
        return {'section': 'projects', 'source': value, 'fields': {'description': {'value': value, 'quote': value}}}
    respond({'records': [header(first, '2025.06', '2025.09', first_header),
                         *map(fragment, paragraphs[:3]), header(second, '2025.10', '2026.05', second_header),
                         *map(fragment, paragraphs[3:])]})
    response = client.post('/api/v1/resumes', files={'file': ('projects.txt', source.encode(), 'text/plain')})
    assert response.status_code == 201, response.text
    draft = response.json()['versions'][0]
    projects = draft['content']['projects']
    assert [entry['title'] for entry in projects] == [first, second]
    assert [entry['description'] for entry in projects] == ['\n'.join(paragraphs[:3]), '\n'.join(paragraphs[3:])]
    for entry in projects:
        path = 'projects.' + entry['id'] + '.description'
        start, end = draft['source_spans'][path]
        assert source[start:end] == entry['description']
    assert draft['ai_status']['status'] == 'success'


@pytest.mark.parametrize('boundary', ['教育经历', '2024.01—2024.12\n另一项目', '无法归属的新标题'])
def test_project_fragments_do_not_cross_unrelated_source_blocks(client, deepseek, boundary):
    respond, _ = deepseek
    register(client)
    source = '项目经历\n项目名称：系统项目\n首段描述\n' + boundary + '\n其他说明'
    respond({'records': [
        {'section': 'projects', 'source': '项目名称：系统项目', 'fields': {'title': {'value': '系统项目', 'quote': '项目名称：系统项目'}}},
        *[{'section': 'projects', 'source': value, 'fields': {'description': {'value': value, 'quote': value}}} for value in ['首段描述', '其他说明']],
    ]})
    response = client.post('/api/v1/resumes', files={'file': ('boundary.txt', source.encode(), 'text/plain')})
    assert response.status_code == 201, response.text
    projects = response.json()['versions'][0]['content']['projects']
    assert len(projects) == 2
    assert projects[0]['description'] == '首段描述'
    assert projects[1]['description'] == '其他说明'


def test_ambiguous_repeated_project_fragments_are_not_assigned_to_the_first_project(client, deepseek):
    respond, _ = deepseek
    register(client)
    source = '项目经历\n项目名称：第一项目\n负责测试\n项目名称：第二项目\n负责测试'
    records = []
    for title in ['第一项目', '第二项目']:
        quote = '项目名称：' + title
        records.extend([
            {'section': 'projects', 'source': quote, 'fields': {'title': {'value': title, 'quote': quote}}},
            {'section': 'projects', 'source': '负责测试', 'fields': {'description': {'value': '负责测试', 'quote': '负责测试'}}},
        ])
    respond({'records': records})
    response = client.post('/api/v1/resumes', files={'file': ('ambiguous.txt', source.encode(), 'text/plain')})
    assert response.status_code == 201, response.text
    projects = response.json()['versions'][0]['content']['projects']
    assert len(projects) == 4
    assert all(not row['description'] for row in projects if row['title'])


@pytest.mark.parametrize('kind', ['txt', 'docx'])
def test_project_headers_keep_source_descriptions_when_model_quotes_drop_bullets(client, deepseek, kind):
    import io
    from docx import Document
    respond, _ = deepseek
    register(client)
    blocks = [
        '2025.06—2025.09\n图像分类项目\n▪ 数据清洗。\n▪ 模型训练。',
        '2025.10—2026.05\n目标检测项目\n▪ 图像标注。\n▪ 模型评估。',
    ]
    source = '项目经历\n' + '\n'.join(blocks)
    records = []
    for block, title in zip(blocks, ['图像分类项目', '目标检测项目']):
        description = '\n'.join(block.splitlines()[2:])
        invalid_quote = description.replace('▪ ', '')
        records.append({'section': 'projects', 'source': block, 'fields': {
            'title': {'value': title, 'quote': title},
            'description': {'value': invalid_quote, 'quote': invalid_quote},
        }})
    respond({'records': records})
    data, mime = source.encode(), 'text/plain'
    if kind == 'docx':
        document = Document()
        for line in source.splitlines():
            document.add_paragraph(line)
        stream = io.BytesIO(); document.save(stream)
        data, mime = stream.getvalue(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    response = client.post('/api/v1/resumes', files={'file': ('source.' + kind, data, mime)})
    assert response.status_code == 201, response.text
    draft = response.json()['versions'][0]
    assert [row['description'] for row in draft['content']['projects']] == [
        '▪ 数据清洗。\n▪ 模型训练。', '▪ 图像标注。\n▪ 模型评估。',
    ]
    for row in draft['content']['projects']:
        a, b = draft['source_spans']['projects.' + row['id'] + '.description']
        assert draft['source_text'][a:b] == row['description']
    assert draft['ai_status']['status'] == 'partial'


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
    assert draft['status'] == 'confirmed' and draft['auto_saved'] is True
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


@pytest.mark.parametrize('envelope', [None, [], {'choices': [None]}, {'choices': {'0': {}}}, {'choices': [{'finish_reason': 'stop', 'message': None}]}])
def test_malformed_provider_envelope_preserves_uploaded_source(client, deepseek, envelope):
    respond, _ = deepseek
    register(client)
    respond(envelope, envelope=True)
    source = '姓名：李明\n真实内容'
    response = client.post('/api/v1/resumes', files={'file': ('fallback.txt', source.encode(), 'text/plain')})
    assert response.status_code == 201, response.text
    resume = response.json()
    draft = resume['versions'][0]
    assert draft['ai_status']['code'] == 'invalid_output'
    assert draft['content']['personal']['name'] == '李明'
    assert draft['source_text'] == source
    assert client.get('/api/v1/resumes/' + resume['id'] + '/file').content == source.encode()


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


@pytest.mark.parametrize('birthday', ['2004-99', '2004-02-30'])
def test_invalid_calendar_birth_dates_are_left_for_review(client, deepseek, birthday):
    respond, _ = deepseek
    register(client)
    source = '出生年月：' + birthday
    respond({'personal': {'birth_date': {'value': birthday, 'quote': source}}})
    draft = client.post('/api/v1/resumes', files={'file': ('dates.txt', source.encode(), 'text/plain')}).json()['versions'][0]
    assert draft['content']['personal']['birth_date'] == ''
    assert birthday in draft['content']['other']


def test_in_progress_degree_cannot_become_attained_education(client, deepseek):
    respond, _ = deepseek
    register(client)
    source = '教育经历\n某大学 硕士在读\n开始时间：2024-99'
    respond({'records': [{'section': 'education', 'source': source, 'fields': {
        'organization': {'value': '某大学', 'quote': '某大学 硕士在读'},
        'degree': {'value': '硕士', 'quote': '某大学 硕士在读'},
        'start': {'value': '2024-99', 'quote': '开始时间：2024-99'},
    }}]})
    draft = client.post('/api/v1/resumes', files={'file': ('education.txt', source.encode(), 'text/plain')}).json()['versions'][0]
    assert draft['content']['education'][0]['degree'] != '硕士'
    assert draft['content']['education'][0]['start'] == ''
    assert '硕士在读' in draft['content']['other']
    confirmed = client.patch('/api/v1/resume-versions/' + draft['id'], json={'name': '核对', 'content': draft['content']}).json()
    assert 'education' not in confirmed['parsed_profile']['fields']


def test_parenthesized_degree_status_remains_unattained_after_confirmation(client, deepseek):
    respond, _ = deepseek
    register(client)
    source = '教育经历\n学校：某大学\n学历：硕士（在读）'
    respond({'records': [{'section': 'education', 'source': source, 'fields': {
        'organization': {'value': '某大学', 'quote': '学校：某大学'},
        'degree': {'value': '硕士（在读）', 'quote': '学历：硕士（在读）'},
    }}]})
    draft = client.post('/api/v1/resumes', files={'file': ('education.txt', source.encode(), 'text/plain')}).json()['versions'][0]
    assert draft['content']['education'][0]['degree'] == '硕士（在读）'
    confirmed = client.patch('/api/v1/resume-versions/' + draft['id'], json={'name': '核对', 'content': draft['content']}).json()
    assert 'education' not in confirmed['parsed_profile']['fields']


def test_intent_cannot_consume_city_from_historical_work_context(client, deepseek):
    respond, _ = deepseek
    register(client)
    source = '求职意向：Java工程师\n工作经历：上海某公司'
    respond({'expectations': [{'source': source, 'positions': [{'value': 'Java工程师', 'quote': '求职意向：Java工程师'}], 'locations': [{'value': '上海', 'quote': '工作经历：上海某公司'}]}]})
    draft = client.post('/api/v1/resumes', files={'file': ('intent.txt', source.encode(), 'text/plain')}).json()['versions'][0]
    assert not any(item.get('locations') for item in draft['suggested_expectations'])
    assert '上海某公司' in draft['content']['other'] or '上海某公司' in str(draft['content']['work'])


def test_records_over_the_section_limit_remain_in_unassigned_content(client, deepseek):
    respond, _ = deepseek
    register(client)
    titles = [f'项目事实{i:03d}' for i in range(51)]
    source = '项目经历\n' + '\n'.join('项目名称：' + title for title in titles)
    respond({'records': [{'section': 'projects', 'source': '项目名称：' + title, 'fields': {'title': {'value': title, 'quote': '项目名称：' + title}}} for title in titles]})
    draft = client.post('/api/v1/resumes', files={'file': ('projects.txt', source.encode(), 'text/plain')}).json()['versions'][0]
    assert len(draft['content']['projects']) == 50
    assert titles[-1] in draft['content']['other']
