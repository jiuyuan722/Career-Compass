from uuid import uuid4
from fastapi.testclient import TestClient

from test_main import client, app, register


def completion(draft, **kwargs):
    request_id = str(uuid4())
    return {'request_id': request_id, 'resume': {'name': '已核对简历', 'content': draft['content']},
            'expectations': {'request_id': request_id, 'base': [], 'items': [{'id': str(uuid4()), 'filters': {'locations': ['郑州']}}]}, **kwargs}


def test_completion_saves_visible_resume_and_expectations_once(client):
    register(client)
    source = '姓名：张华\n未归类备注：旧事实'
    draft = client.post('/api/v1/resumes', files={'file': ('resume.txt', source.encode(), 'text/plain')}).json()['versions'][0]
    body = completion(draft)
    body['resume']['content']['other'] = '用户看不到的旧事实'
    url = '/api/v1/resume-versions/' + draft['id'] + '/complete'
    first = client.post(url, json=body)
    assert first.status_code == 201, first.text
    result = first.json()
    assert result['version']['text'] == '姓名：张华'
    assert result['version']['content']['other'] == ''
    assert result['version']['source_text'] == source
    assert result['version']['expectation_snapshot'] == result['expectations']
    assert client.post(url, json=body).json() == result
    assert len(client.get('/api/v1/resumes').json()[0]['versions']) == 2
    assert len(client.get('/api/v1/job-expectations').json()) == 1


def test_completion_rolls_back_expectations_when_resume_validation_fails(client):
    register(client)
    draft = client.post('/api/v1/resumes/text', json={'name': '原稿', 'text': '姓名：张华'}).json()['versions'][0]
    body = completion(draft)
    body['resume']['source_spans'] = {'personal.name': [0, 999999]}
    response = client.post('/api/v1/resume-versions/' + draft['id'] + '/complete', json=body)
    assert response.status_code == 422
    assert client.get('/api/v1/job-expectations').json() == []
    assert client.get('/api/v1/resumes').json()[0]['versions'] == [draft]


def test_completion_conflicts_preserve_other_page_changes_and_history(client):
    register(client)
    draft = client.post('/api/v1/resumes/text', json={'name': '原稿', 'text': '姓名：张华'}).json()['versions'][0]
    body = completion(draft)
    saved = client.post('/api/v1/job-expectations', json={'filters': {'locations': ['北京']}}).json()
    url = '/api/v1/resume-versions/' + draft['id'] + '/complete'
    assert client.post(url, json=body).status_code == 409
    assert client.get('/api/v1/job-expectations').json() == [saved]
    assert len(client.get('/api/v1/resumes').json()[0]['versions']) == 1
    body['expectations']['base'] = [{'id': saved['id'], 'revision': saved['revision']}]
    body['expectations']['items'] = [{'id': saved['id'], 'filters': {'locations': ['郑州']}}]
    completed = client.post(url, json=body)
    assert completed.status_code == 201, completed.text
    body['resume']['name'] = '不同提交'
    assert client.post(url, json=body).status_code == 409
    with TestClient(client.app) as other:
        register(other, 'another@example.com')
        assert other.post(url, json=body).status_code == 404


def test_hidden_other_alone_cannot_confirm_and_manual_text_still_works(client):
    register(client)
    draft = client.post('/api/v1/resumes/text', json={'name': '手动', 'text': '用户可见的完整正文'}).json()['versions'][0]
    assert client.post('/api/v1/resume-versions/' + draft['id'] + '/complete', json=completion(draft)).status_code == 422
    confirmed = client.patch('/api/v1/resume-versions/' + draft['id'], json={'name': '手动', 'text': '用户可见的完整正文'})
    assert confirmed.status_code == 201
    assert confirmed.json()['text'] == '用户可见的完整正文'


def test_old_expectation_receipt_cannot_bypass_completion_conflict_check(client):
    register(client)
    draft = client.post('/api/v1/resumes/text', json={'name': '原稿', 'text': '姓名：张华'}).json()['versions'][0]
    body = completion(draft)
    saved = client.put('/api/v1/job-expectations', json=body['expectations']).json()
    changed = client.patch('/api/v1/job-expectations/' + saved[0]['id'], json={'revision': saved[0]['revision'], 'filters': {'locations': ['北京']}}).json()
    response = client.post('/api/v1/resume-versions/' + draft['id'] + '/complete', json=body)
    assert response.status_code == 409
    assert client.get('/api/v1/job-expectations').json() == [changed]
    assert len(client.get('/api/v1/resumes').json()[0]['versions']) == 1


def test_structured_manual_resume_creates_one_confirmed_version_and_syncs_expectations(client):
    register(client)
    body = completion({'content': {'personal': {'name': '张华'}, 'other': '隐藏正文'}})
    url = '/api/v1/resumes/structured'
    response = client.post(url, json=body)
    assert response.status_code == 201, response.text
    result = response.json()
    version = result['version']
    assert version['status'] == 'confirmed'
    assert version['number'] == 1
    assert version['text'] == '姓名：张华'
    assert version['expectation_snapshot'] == result['expectations']
    assert client.post(url, json=body).json() == result
    resumes = client.get('/api/v1/resumes').json()
    assert len(resumes) == 1
    assert resumes[0]['structured_manual'] is True
    assert resumes[0]['versions'] == [version]
    assert client.get('/api/v1/job-expectations').json() == result['expectations']


def test_structured_manual_save_without_expectation_edits_uses_current_saved_groups(client):
    register(client)
    saved = client.post('/api/v1/job-expectations', json={'filters': {'locations': ['北京']}}).json()
    body = {'request_id': str(uuid4()), 'resume': {'name': '手填简历', 'content': {'advantages': '编写课程项目'}}}
    result = client.post('/api/v1/resumes/structured', json=body)
    assert result.status_code == 201, result.text
    assert result.json()['version']['expectation_snapshot'] == [saved]
    assert client.get('/api/v1/job-expectations').json() == [saved]


def test_structured_manual_save_conflict_and_validation_leave_no_partial_resume(client):
    register(client)
    saved = client.post('/api/v1/job-expectations', json={'filters': {'locations': ['北京']}}).json()
    body = completion({'content': {'advantages': '编写课程项目'}})
    url = '/api/v1/resumes/structured'
    assert client.post(url, json=body).status_code == 409
    body['expectations']['base'] = [{'id': saved['id'], 'revision': saved['revision']}]
    body['resume']['source_spans'] = {'advantages': [0, 999]}
    assert client.post(url, json=body).status_code == 422
    assert client.get('/api/v1/resumes').json() == []
    assert client.get('/api/v1/job-expectations').json() == [saved]
