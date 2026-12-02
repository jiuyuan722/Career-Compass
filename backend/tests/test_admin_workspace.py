"""Admin contracts: access boundaries, atomic maintenance and resumable import batches."""
import asyncio
from copy import deepcopy
import io
import json
from uuid import uuid4

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import select

from app.modules.administration import question_imports as imports
from app.integrations import llm
from app.database import AdminAudit, InterviewQuestion, QuestionImport, User
from app.modules.interviews.question_bank import matching
from test_main import app, client, catalog_admin, register


@pytest.fixture(autouse=True)
def deterministic_worker(monkeypatch):
    async def idle(self):
        await asyncio.Future()
    monkeypatch.setattr(imports.Worker, 'run', idle)


@pytest.fixture()
def admin(client):
    return catalog_admin(client)


def question(**overrides):
    return {'question': '解释数据库事务的原子性？', 'module': '岗位专业能力', 'indicator_ids': ['knowledge'],
            'job_keywords': ['开发'], 'knowledge_points': ['数据库'], 'reference_answer': '事务中的操作全部成功或全部失败。',
            'reference_points': ['不可分割'], 'anchors': ['未理解', '部分理解', '基本正确', '能举例', '能分析边界'], **overrides}


def xlsx(rows):
    book = Workbook()
    sheet = book.active
    sheet.append(['题目', '答案'])
    for row in rows:
        sheet.append(row)
    data = io.BytesIO()
    book.save(data)
    return data.getvalue()


def upload(admin, raw, filename='题库.xlsx', mime='application/octet-stream'):
    response = admin.post('/api/v1/admin/question-imports', files={'file': (filename, raw, mime)})
    assert response.status_code == 202, response.text
    return response.json()['id']


def complete(client, rid, monkeypatch, concerns=None):
    def generate(schema, task, context, config=None):
        assert schema is imports.Converted
        base = question()
        return schema(**{k: base[k] for k in ('module', 'indicator_ids', 'job_keywords', 'knowledge_points', 'reference_points', 'anchors')}, concerns=concerns or [])
    monkeypatch.setattr(llm, 'generate', generate)
    worker = imports.Worker(client.app.state.sessions)
    for _ in range(20):
        with client.app.state.sessions() as session:
            if session.get(QuestionImport, rid).status not in {'queued', 'running'}:
                break
        assert worker.step()
    with client.app.state.sessions() as session:
        return imports.task_data(session.get(QuestionImport, rid))


def test_admin_boundary_user_fields_disable_restore_reset_and_audit(client, admin):
    student = register(client, 'account-owner')
    assert client.get('/api/v1/admin/users').status_code == 403
    assert admin.get('/api/v1/resumes').status_code == 403
    users = admin.get('/api/v1/admin/users?keyword=account-owner').json()
    assert users['total'] == 1
    data = users['items'][0]
    assert set(data) == {'id', 'username', 'name', 'enabled', 'created_at', 'last_login_at'}
    assert data['created_at'] and data['last_login_at']
    root = f"/api/v1/admin/users/{student['id']}"
    assert admin.patch(root+'/status', json={'enabled': False}).status_code == 200
    assert client.get('/api/v1/auth/me').status_code == 401
    assert client.post('/api/v1/auth/login', json={'username': 'account-owner', 'password': 'test-password-123'}).status_code == 403
    assert admin.patch(root+'/status', json={'enabled': True}).status_code == 200
    result = admin.post(root+'/reset-password')
    password = result.json()['temporary_password']
    assert client.post('/api/v1/auth/login', json={'username': 'account-owner', 'password': 'test-password-123'}).status_code == 401
    response = client.post('/api/v1/auth/login', json={'username': 'account-owner', 'password': password})
    assert response.json()['must_change_password'] is True
    assert client.get('/api/v1/jobs').status_code == 403
    assert client.post('/api/v1/auth/password', json={'password': password}).status_code == 422
    assert client.post('/api/v1/auth/password', json={'password': 'new-student-password'}).json()['must_change_password'] is False
    assert client.get('/api/v1/jobs').status_code == 200
    assert client.post('/api/v1/auth/password', json={'password': 'another-new-password'}).status_code == 403
    audit = admin.get('/api/v1/admin/audits?action=user.reset_password').json()
    assert audit['total'] == 1 and password not in json.dumps(audit)
    assert 'password_hash' not in json.dumps(audit)
    assert admin.patch(f"/api/v1/admin/users/{admin.get('/api/v1/auth/me').json()['id']}/status", json={'enabled': False}).status_code == 404


def test_job_batches_are_atomic_and_audited(admin):
    def create(title):
        r = admin.post('/api/v1/admin/jobs', json={'title': title, 'description': '开发职责', 'category': 'full_time', 'source_url': 'https://example.com/job'})
        assert r.status_code == 201, r.text
        return r.json()
    a, b = create('Java'), create('Python')
    assert admin.get('/api/v1/admin/jobs?page=1&keyword=Java').json()['total'] == 1
    root = '/api/v1/admin/job-batches'
    response = admin.post(root, json={'status': 'published', 'items': [{'id': a['id'], 'revision': 1}, {'id': b['id'], 'revision': 99}]})
    assert response.status_code == 409
    assert all(j['status'] == 'needs_review' for j in admin.get('/api/v1/admin/jobs').json())
    assert admin.get('/api/v1/admin/audits?action=job.update').json()['total'] == 0
    assert admin.post(root, json={'status': 'published', 'items': [{'id': a['id'], 'revision': 1}, {'id': b['id'], 'revision': 1}]}).status_code == 200
    assert admin.get('/api/v1/admin/audits?action=job.update').json()['total'] == 2
    assert admin.post(root, json={'status': 'inactive', 'items': [{'id': a['id'], 'revision': 2}, {'id': a['id'], 'revision': 2}]}).status_code == 422


def test_question_disable_snapshot_and_version_conflict(client, admin):
    created = admin.post('/api/v1/admin/interview-questions', json=question(knowledge_points=['关系型存储'], job_keywords=['后端开发'])).json()
    assert admin.get('/api/v1/admin/interview-questions?page=1&keyword=关系型').json()['total'] == 1
    assert admin.get('/api/v1/admin/interview-questions?page=1&keyword=后端').json()['total'] == 1
    with client.app.state.sessions() as session:
        frozen = deepcopy(matching(session, {'title': '后端开发'}))
    saved = {k: v for k, v in created.items() if k not in {'id', 'created_at', 'updated_at'}}
    assert admin.put('/api/v1/admin/interview-questions/'+created['id'], json={**saved, 'enabled': False}).status_code == 200
    assert admin.put('/api/v1/admin/interview-questions/'+created['id'], json=saved).status_code == 409
    assert admin.get('/api/v1/admin/interview-questions?page=1&enabled=false&keyword=数据库').json()['total'] == 1
    with client.app.state.sessions() as session:
        assert matching(session, {'title': '后端开发'}) == []
    assert frozen[0]['question'] == created['question']
    assert admin.delete('/api/v1/admin/interview-questions/'+created['id']).status_code == 204
    assert admin.get('/api/v1/admin/audits?action=question.delete').json()['total'] == 1


def test_xlsx_partial_success_duplicates_missing_answer_and_retry(client, admin, monkeypatch):
    rid = upload(admin, xlsx([['什么是原子性？', '全部成功或失败'], ['什么是原子性？', '全部成功或失败'], ['没有答案？', None]]))
    task = complete(client, rid, monkeypatch)
    assert task['counts']['imported'] == 1
    assert task['counts']['skipped'] == 1
    assert task['counts']['failed'] == 1
    failed = next(i for i in task['items'] if i['status'] == 'failed')
    root = f'/api/v1/admin/question-imports/{rid}'
    body = {'question': '补充题目？', 'answer': '补充答案', 'revision': task['revision']}
    assert admin.post(root+f"/items/{failed['id']}/retry", json=body).status_code == 200
    complete(client, rid, monkeypatch)
    assert admin.post(root+f"/items/{failed['id']}/retry", json=body).status_code == 409
    final = admin.get(root).json()
    assert final['counts']['imported'] == 2 and final['counts']['failed'] == 0
    assert next(i for i in final['items'] if i['id'] == failed['id'])['original']['answer'] == ''
    assert 'raw' not in admin.get(root).text and 'lease' not in admin.get(root).text
    assert admin.get(root+'/issues').headers['content-disposition'].startswith('attachment')
    assert len(admin.get('/api/v1/admin/interview-questions').json()) == 2


@pytest.mark.parametrize('action', ['keep', 'separate', 'replace'])
def test_conflicting_answers_require_explicit_resolution(client, admin, monkeypatch, action):
    existing = admin.post('/api/v1/admin/interview-questions', json=question(question='相同题目？', reference_answer='旧答案')).json()
    rid = upload(admin, xlsx([['相同题目？', '新答案']]))
    task = complete(client, rid, monkeypatch)
    current = task['items'][0]
    assert current['status'] == 'needs_review' and current['conflicts'][0]['id'] == existing['id']
    root = f"/api/v1/admin/question-imports/{rid}/items/{current['id']}/resolve"
    body = {'revision': task['revision'], 'action': action, 'candidate': current['candidate'], 'target_id': existing['id'], 'target_version': existing['version']}
    assert admin.post(root, json={**body, 'action': 'approve'}).status_code == 409
    response = admin.post(root, json=body)
    assert response.status_code == 200, response.text
    rows = admin.get('/api/v1/admin/interview-questions').json()
    assert len(rows) == (2 if action == 'separate' else 1)
    if action == 'replace':
        assert rows[0]['reference_answer'] == '新答案' and rows[0]['version'] == 2
    if action == 'keep':
        assert rows[0]['reference_answer'] == '旧答案'
    assert admin.post(root, json=body).status_code == 409


def test_suspect_answer_does_not_enter_catalogue(client, admin, monkeypatch):
    rid = upload(admin, xlsx([['疑似错误问题？', '疑似错误答案']]))
    task = complete(client, rid, monkeypatch, concerns=['答案疑似错误，请核对'])
    assert task['counts']['needs_review'] == 1
    assert admin.get('/api/v1/admin/interview-questions').json() == []


def test_code_answers_with_different_case_are_not_silently_deduplicated(client, admin, monkeypatch):
    admin.post('/api/v1/admin/interview-questions', json=question(question='Python真假值？', reference_answer='True'))
    rid = upload(admin, xlsx([['Python真假值？', 'true']]))
    task = complete(client, rid, monkeypatch)
    assert task['counts']['skipped'] == 0
    assert task['counts']['needs_review'] == 1


def test_worker_does_not_claim_a_live_lease_and_recovers_other_expired_tasks(client, admin, monkeypatch):
    first = upload(admin, xlsx([['第一个题？', '第一个答案']]))
    second = upload(admin, xlsx([['第二个题？', '第二个答案']]))
    import time
    with client.app.state.sessions.begin() as session:
        for rid, until in ((first, time.time()+600), (second, 1)):
            row = session.get(QuestionImport, rid)
            row.status = 'running'
            row.payload = {**row.payload, 'lease': 'other-process', 'lease_until': until}
    complete(client, second, monkeypatch)
    with client.app.state.sessions() as session:
        assert session.get(QuestionImport, first).payload['lease'] == 'other-process'
        assert session.get(QuestionImport, first).status == 'running'
        assert session.get(QuestionImport, second).status == 'completed'
    assert imports.Worker(client.app.state.sessions).step() is False


def test_word_and_pdf_extraction_preserve_source_and_report_hallucination(monkeypatch):
    doc = Document()
    doc.add_paragraph('问题：什么是事务？')
    doc.add_paragraph('答案：一组操作。')
    stream = io.BytesIO()
    doc.save(stream)
    def generate(schema, *args, **kwargs):
        return schema(pairs=[{'question': '什么是事务？', 'answer': '一组操作。'}, {'question': '凭空生成？', 'answer': '不存在的答案'}])
    monkeypatch.setattr(llm, 'generate', generate)
    pairs = imports.extract_pairs(stream.getvalue(), '.docx')
    assert 'error' not in pairs[0] and 'error' in pairs[1]
    # The common PDF extractor owns text/OCR; the importer consumes the same result.
    monkeypatch.setattr(imports.documents, 'extract_detail', lambda *args: {'text': '什么是事务？一组操作。', 'error': None})
    assert imports.extract_pairs(b'pdf', '.pdf')[0]['answer'] == '一组操作。'


def test_worker_lease_recovery_and_file_failure_retry(client, admin, monkeypatch):
    rid = upload(admin, xlsx([['什么是原子性？', '全部成功或失败']]))
    with client.app.state.sessions.begin() as session:
        row = session.get(QuestionImport, rid)
        row.status = 'running'
        row.payload = {**row.payload, 'lease': 'dead-process', 'lease_until': 1}
    task = complete(client, rid, monkeypatch)
    assert task['counts']['imported'] == 1
    assert imports.Worker(client.app.state.sessions).step() is False
    raw = io.BytesIO()
    book = Document()
    book.add_paragraph('无法识别题目')
    book.save(raw)
    rid = upload(admin, raw.getvalue(), '题目.docx')
    monkeypatch.setattr(llm, 'generate', lambda *a, **k: (_ for _ in ()).throw(llm.ModelError('timeout', '模型超时，请重试')))
    assert imports.Worker(client.app.state.sessions).step()
    root = f'/api/v1/admin/question-imports/{rid}'
    assert admin.get(root).json()['error'] == '模型超时，请重试'
    assert admin.post(root+'/retry').status_code == 200


def test_import_rejects_invalid_files_and_student_access(client, admin):
    register(client)
    assert client.get('/api/v1/admin/question-imports').status_code == 403
    assert client.get('/api/v1/admin/audits').status_code == 403
    assert admin.post('/api/v1/admin/question-imports', files={'file': ('fake.xlsx', b'not a workbook')}).status_code == 415
    assert admin.post('/api/v1/admin/question-imports', files={'file': ('fake.pdf', b'not a PDF', 'application/pdf')}).status_code == 415
    assert admin.post('/api/v1/admin/question-imports', files={'file': ('old.xls', b'old')}).status_code == 415
