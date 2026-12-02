from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.integrations import llm
from app.main import create_app


def register(client, username):
    response = client.post('/api/v1/auth/register', json={'username': username, 'password': 'test-password-123'})
    assert response.status_code == 201, response.text


def create_resume(client, content):
    response = client.post('/api/v1/resumes/structured', json={
        'request_id': str(uuid4()), 'resume': {'name': '测试简历', 'content': content},
    })
    assert response.status_code == 201, response.text
    return response.json()['version']


@pytest.fixture()
def client(tmp_path):
    with TestClient(create_app(f"sqlite:///{(tmp_path / 'profiles.db').as_posix()}", tmp_path / 'files')) as client:
        register(client, 'profile-owner')
        yield client


def test_profile_is_grounded_cached_and_scoped_to_one_saved_version(client, monkeypatch):
    version = create_resume(client, {
        'personal': {'name': '学生姓名', 'phone': '13800000000', 'email': 'student@example.com'},
        'projects': [{'title': '数据平台', 'description': '使用 SQL 清洗数据'}],
        'skills': [{'title': 'Python'}],
        'other': '其他字段中的个人联系信息',
    })
    path = f"/api/v1/resume-versions/{version['id']}/career-profile"
    calls = []

    def generate(schema, prompt, context):
        calls.append(context)
        assert context['sources']['projects-1']['excerpts'] == ['数据平台', '使用 SQL 清洗数据']
        assert all(secret not in str(context) for secret in ('学生姓名', '13800000000', 'student@example.com', '个人联系信息'))
        project = {'source_id': 'projects-1', 'quote': '使用 SQL 清洗数据'}
        return schema.model_validate({
            'strengths': [
                {'title': '数据清洗', 'reason': '有具体项目应用', **project},
                {'title': '不成立的依据', 'reason': '来源与原文不匹配', **project, 'quote': 'Python'},
            ],
            'directions': [{'title': '数据分析', 'reason': '已有处理数据的经历', **project}],
        })

    monkeypatch.setattr(llm, 'generate', generate)
    result = client.post(path)
    assert result.status_code == 200, result.text
    profile = result.json()
    assert profile['strengths'] == [{
        'title': '数据清洗', 'reason': '有具体项目应用', 'source': '项目经历', 'quote': '使用 SQL 清洗数据',
    }]
    assert profile['directions'][0]['title'] == '数据分析'
    assert client.post(path).json() == profile
    assert len(calls) == 1

    newer = client.patch(f"/api/v1/resume-versions/{version['id']}", json={
        'name': '测试简历', 'text': '专业技能\n技能名称：Java',
    })
    assert newer.status_code == 201, newer.text
    versions_path = f"/api/v1/resumes/{version['resume_id']}/versions"
    versions = {row['id']: row for row in client.get(versions_path).json()}
    assert 'career_profile' not in versions[newer.json()['id']]
    assert versions[version['id']]['career_profile'] == profile

    client.post('/api/v1/auth/logout')
    register(client, 'another-account')
    assert client.post(path).status_code == 404
    assert client.get(versions_path).status_code == 404


def test_profile_rejects_unsaved_resumes_and_retries_without_caching_invalid_results(client, monkeypatch):
    unconfirmed = client.post('/api/v1/resumes/text', json={
        'name': '未确认简历', 'text': '专业技能\n技能名称：SQL',
    }).json()['versions'][0]
    empty = create_resume(client, {'personal': {'name': '学生姓名'}})
    monkeypatch.setattr(llm, 'generate', lambda *args: pytest.fail('model should not be called'))
    for version in (unconfirmed, empty):
        assert client.post(f"/api/v1/resume-versions/{version['id']}/career-profile").status_code == 409

    version = create_resume(client, {'skills': [{'title': 'SQL'}]})
    path = f"/api/v1/resume-versions/{version['id']}/career-profile"
    monkeypatch.setattr(llm, 'generate', lambda schema, *_: schema.model_validate({
        'strengths': [{'title': '伪造能力', 'reason': '不会被保存', 'source_id': 'skills-1', 'quote': 'Java'}], 'directions': [],
    }))
    assert client.post(path).status_code == 502

    monkeypatch.setattr(llm, 'generate', lambda schema, *_: schema.model_validate({'strengths': [], 'directions': []}))
    saved = client.post(path)
    assert saved.status_code == 200, saved.text
    assert saved.json() == {'strengths': [], 'directions': []}
    assert client.delete(f"/api/v1/resumes/{version['resume_id']}").status_code == 204
    assert client.post(path).status_code == 404
