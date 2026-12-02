import io
import socket
from uuid import uuid4

import pytest
import pymupdf
from PIL import Image
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.integrations import documents
from app.integrations import llm
from app.modules.materials import engine as materials
from app.integrations import ocr
from app.main import create_app


def image_bytes():
    data = io.BytesIO()
    Image.new('RGB', (600, 240), 'white').save(data, format='PNG')
    return data.getvalue()


@pytest.fixture()
def client(tmp_path):
    with TestClient(create_app(f"sqlite:///{(tmp_path / 'test.db').as_posix()}", tmp_path / 'files')) as client:
        assert client.post('/api/v1/auth/register', json={'username': 'ocr-student', 'password': 'ocr-password-123'}).status_code == 201
        yield client


def test_image_validation_and_missing_models(monkeypatch, tmp_path):
    monkeypatch.setenv('OCR_MODEL_DIR', str(tmp_path / 'missing'))
    data = image_bytes()
    assert documents.check_upload('scan.png', 'image/png', data) == '.png'
    result = documents.extract_detail(data, '.png')
    assert not result['text'] and 'prepare_ocr' in result['error']
    with pytest.raises(HTTPException):
        documents.check_upload('fake.jpg', 'image/jpeg', data)
    with pytest.raises(HTTPException):
        documents.check_upload('fake.png', 'image/png', b'not an image')
    monkeypatch.setattr(ocr, 'MAX_PIXELS', 100)
    with pytest.raises(HTTPException):
        documents.check_upload('large.png', 'image/png', data)


def test_mixed_pdf_preserves_pages_and_only_scans_images(monkeypatch):
    calls = []
    def recognize(raw):
        calls.append(raw)
        return {'text': '姓名：张三', 'lines': [{'text': '姓名：张三', 'confidence': .98}]}
    monkeypatch.setattr(ocr, 'recognize', recognize)
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((60, 60), 'Text resume SQL')
        pdf.new_page().insert_image(pymupdf.Rect(10, 10, 400, 200), stream=image_bytes())
        result = documents.extract_detail(pdf.tobytes(), '.pdf')
    assert result['error'] is None
    assert 'Text resume SQL' in result['text'] and '张三' in result['text']
    assert [p['method'] for p in result['pages']] == ['text', 'ocr']
    assert len(calls) == 1
    assert isinstance(calls[0], Image.Image) and calls[0].mode == 'RGB'
    assert result['pages'][1]['lines'][0]['confidence'] == .98
    monkeypatch.setattr(ocr, 'MAX_PAGES', 0)
    with pymupdf.open() as pdf:
        pdf.new_page()
        assert '拆分' in documents.extract_detail(pdf.tobytes(), '.pdf')['error']


def test_image_resume_and_material_lifecycle(client, monkeypatch, tmp_path):
    monkeypatch.setattr(ocr, 'recognize', lambda raw: {'text': '姓名：张三\n发证机构：测试学校\n证书编号：A001\n发证日期：2026-01-01', 'lines': [{'text': '姓名：张三', 'confidence': .97}]})
    data = image_bytes()
    resume = client.post('/api/v1/resumes', files={'file': ('resume.png', data, 'image/png')})
    assert resume.status_code == 201
    version = resume.json()['versions'][0]
    assert version['status'] == 'confirmed' and version['auto_saved'] is True
    assert version['extraction_pages'][0]['method'] == 'ocr'
    response = client.post('/api/v1/materials', data={'category': 'certificate'}, files={'file': ('certificate.png', data, 'image/png')})
    assert response.status_code == 201, response.text
    item = response.json(); rid = item['id']
    assert len(item['fields']) == 4
    assert client.get(f'/api/v1/materials/{rid}/file').content == data
    confirmed = client.patch(f'/api/v1/materials/{rid}', json={'name': '证书', 'text': '姓名：李四\n编号：B002', 'category': 'certificate', 'revision': item['revision']})
    assert confirmed.status_code == 200
    assert confirmed.json()['fields'][0]['value'] == '李四'
    assert confirmed.json()['status'] == 'confirmed'
    assert client.patch(f'/api/v1/materials/{rid}', json={'name': 'old', 'text': 'old', 'revision': item['revision']}).status_code == 409
    assert client.post(f'/api/v1/materials/{rid}/reparse').status_code == 409
    client.post('/api/v1/auth/logout')
    client.post('/api/v1/auth/register', json={'username': 'other-ocr', 'password': 'ocr-password-123'})
    assert client.get('/api/v1/materials').json() == []
    for method, path in [('get', 'file'), ('post', 'reparse')]:
        assert getattr(client, method)(f'/api/v1/materials/{rid}/{path}').status_code == 404
    assert client.delete(f'/api/v1/materials/{rid}').status_code == 404
    assert client.patch(f'/api/v1/materials/{rid}', json={'name': 'x', 'text': 'y', 'revision': 1}).status_code == 404
    client.post('/api/v1/auth/logout')
    client.post('/api/v1/auth/login', json={'username': 'ocr-student', 'password': 'ocr-password-123'})
    assert client.delete(f'/api/v1/materials/{rid}').status_code == 204
    assert client.get('/api/v1/materials').json() == []


def test_failed_material_retry_and_account_file_cleanup(client, monkeypatch, tmp_path):
    monkeypatch.setattr(ocr, 'recognize', lambda raw: {'text': '', 'lines': []})
    files = {'file': ('empty.png', image_bytes(), 'image/png')}
    item = client.post('/api/v1/materials', files=files).json()
    assert item['status'] == 'parse_failed'
    monkeypatch.setattr(ocr, 'recognize', lambda raw: {'text': '编号：123', 'lines': []})
    retried = client.post(f"/api/v1/materials/{item['id']}/reparse").json()
    assert retried['text'] == '编号：123' and retried['revision'] > item['revision']
    # The storage path belongs to this fixture, never the running app's data.
    from sqlalchemy import select
    from app.database import Resource
    with client.app.state.sessions() as session:
        record = session.scalar(select(Resource).where(Resource.kind == 'material'))
        key = record.payload['file_key']
    assert (tmp_path / 'files' / key).is_file()
    assert client.delete('/api/v1/auth/account').status_code == 204
    assert not (tmp_path / 'files' / key).exists()
    with client.app.state.sessions() as session:
        assert session.scalar(select(Resource).where(Resource.kind == 'material')) is None


def test_label_extraction_does_not_invent_or_hide_candidates():
    text = '张三获得优秀证书\n日期：2026-01-01\n日期：2026-12-31\n姓名：张三'
    result = materials.fields(text)
    assert len(result) == 3
    assert all(field['source'] in text and field['value'] in field['source'] for field in result)


def test_real_local_ocr_without_network():
    if not (ocr.model_dir() / 'manifest.json').exists():
        pytest.skip('Run python -m app.prepare_ocr for the real offline integration test')
    from PIL import ImageDraw, ImageFont
    font_path = 'C:/Windows/Fonts/simhei.ttf'
    if not __import__('pathlib').Path(font_path).is_file():
        pytest.skip('Chinese font is unavailable on this host')
    image = Image.new('RGB', (1100, 400), 'white')
    draw = ImageDraw.Draw(image)
    draw.multiline_text((50, 45), '姓名：张三\n证书编号：ABC123\n发证机构：测试学校', fill='black', font=ImageFont.truetype(font_path, 44), spacing=22)
    raw = io.BytesIO(); image.save(raw, format='PNG')
    from unittest.mock import patch
    # A new engine must initialize and infer with all Python network sockets disabled.
    ocr._engine = None
    with patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')), patch.object(socket, 'create_connection', side_effect=AssertionError('network forbidden')):
        result = ocr.recognize(raw.getvalue())
        assert '张三' in result['text'] and 'ABC123' in result['text']
        assert result['lines']
        with pymupdf.open() as pdf:
            pdf.new_page().insert_image(pymupdf.Rect(30, 30, 550, 230), stream=raw.getvalue())
            parsed = documents.extract_detail(pdf.tobytes(), '.pdf')
            assert parsed['error'] is None and '张三' in parsed['text']


@pytest.mark.parametrize('category', ['education', 'internship', 'certificate'])
def test_material_categories_and_checks(client, monkeypatch, category):
    monkeypatch.setattr(ocr, 'recognize', lambda raw: {'text': '姓名：张三\n证书名称：英语能力证书\n颁发机构：测试机构', 'lines': []})
    response = client.post('/api/v1/materials', data={'category': category}, files={'file': ('material.png', image_bytes(), 'image/png')})
    assert response.status_code == 201
    item = response.json()
    assert item['category'] == category and item['checks']
    assert client.get('/api/v1/materials').json()[0]['checks'] == item['checks']
    saved = client.patch(f"/api/v1/materials/{item['id']}", json={'name': '材料', 'text': item['text'], 'category': category, 'revision': item['revision']})
    assert saved.status_code == 200 and saved.json()['category'] == category


def test_all_certificates_have_flexible_completeness_rules():
    for name in ['英语六级证书', '程序设计竞赛一等奖', '培训结业证书', '软件设计师']:
        text = f'姓名：张三\n证书名称：{name}\n颁发机构：测试机构'
        checks = materials.checks(text, 'certificate')
        assert all(item['status'] == 'recognized' for item in checks)
        assert not any(item['label'] == '编号' for item in checks)
        assert materials.fields(text)[1]['value'] == name
    checks = materials.checks('姓名：张三\n实习单位：测试公司\n岗位：开发\n开始日期：2025.06', 'internship')
    assert any(item['label'] == '结束日期' and item['status'] == 'needs_confirmation' for item in checks)


def test_education_comparison_keeps_values_and_original_evidence():
    version = {'content': {'personal': {'name': '林同学'}, 'education': [
        {'organization': '另一所大学', 'degree': '硕士', 'major': '软件工程'},
        {'organization': '测试大学', 'degree': '本科', 'major': '计算机科学', 'end': '2026-06'},
    ]}}
    text = '姓名：林同学\n毕业院校：测试大学\n学历：本科\n专业：软件工程\n毕业日期：２０２６年６月２０日'
    result = materials.compare_with_resume(text, 'education', version)
    rows = {row['label']: row for row in result['rows']}
    assert not result['message']
    assert rows['姓名']['status'] == rows['学历层次']['status'] == 'matches'
    assert rows['专业'] == {'label': '专业', 'status': 'differs', 'material_values': ['软件工程'],
                           'resume_value': '计算机科学', 'sources': ['专业：软件工程'], 'message': ''}
    assert rows['毕业日期']['status'] == 'matches' and rows['毕业日期']['message']
    assert rows['毕业日期']['material_values'] == ['２０２６年６月２０日']


def test_internship_comparison_only_uses_uniquely_identified_entry():
    version = {'content': {'personal': {'name': '林同学'}, 'work': [
        {'organization': '测试公司', 'role': '前端实习', 'start': '2025-06', 'end': '2025-08'},
        {'organization': '测试公司', 'role': '后端实习', 'start': '2025-07', 'end': '2025-09'},
    ]}}
    basic_text = '姓名：林同学\n实习单位：测试公司'
    ambiguous = materials.compare_with_resume(basic_text, 'internship', version)
    assert '多条' in ambiguous['message']
    assert [row['label'] for row in ambiguous['rows']] == ['姓名']

    text = basic_text + '\n实习岗位：后端实习\n实习时间：2025年7月～2025年10月'
    result = materials.compare_with_resume(text, 'internship', version)
    assert not result['message']
    rows = {row['label']: row for row in result['rows']}
    assert rows['开始日期']['status'] == 'matches'
    assert rows['结束日期']['status'] == 'differs' and rows['结束日期']['resume_value'] == '2025-09'
    assert rows['结束日期']['sources'] == ['实习时间：2025年7月～2025年10月']

    conflicting = basic_text + '\n实习岗位：后端实习\n开始日期：2025.06'
    assert '多条' in materials.compare_with_resume(conflicting, 'internship', version)['message']


def test_legacy_resume_comparison_preserves_ambiguous_certificates_and_dates():
    version = {'text': '姓名：林同学\n资格证书\n证书名称：软件设计师\n颁发机构：测试中心\n取得时间：2026-02'}
    text = '持证人：其他人\n证书名称：软件设计师\n颁发机构：测试中心\n发证机构：另外机构\n取得日期：2026-02-30'
    result = materials.compare_with_resume(text, 'certificate', version)
    rows = {row['label']: row for row in result['rows']}
    assert rows['姓名']['status'] == 'differs'
    assert rows['材料名称']['status'] == 'matches'
    assert rows['单位或机构']['status'] == 'needs_review'
    assert rows['单位或机构']['material_values'] == ['测试中心', '另外机构']
    assert rows['取得日期']['status'] == 'needs_review'
    missing = materials.compare_with_resume('证书名称：另一张证书', 'certificate', version)
    assert '未找到' in missing['message'] and missing['rows'][0]['status'] == 'needs_review'


def test_material_resume_reference_is_private_and_keeps_the_selected_version(client, monkeypatch):
    text = '姓名：林同学\n毕业院校：测试大学\n专业：软件工程\n学历：本科'
    monkeypatch.setattr(ocr, 'recognize', lambda raw: {'text': text, 'lines': []})
    item = client.post('/api/v1/materials', data={'category': 'education'},
                       files={'file': ('material.png', image_bytes(), 'image/png')}).json()
    path = f"/api/v1/materials/{item['id']}"
    content = {'personal': {'name': '林同学'}, 'education': [
        {'organization': '测试大学', 'degree': '本科', 'major': '计算机科学'},
    ]}
    response = client.post('/api/v1/resumes/structured', json={
        'request_id': str(uuid4()), 'resume': {'name': '对照简历', 'content': content},
    })
    assert response.status_code == 201, response.text
    version = response.json()['version']
    query = {'resume_version_id': version['id']}
    payload = {'name': '学历证明', 'category': 'education', 'text': text, 'revision': item['revision']}
    comparison = client.post(path + '/resume-comparison', json=query)
    assert comparison.status_code == 200
    assert any(row['label'] == '专业' and row['status'] == 'differs' for row in comparison.json()['rows'])
    draft = client.post(path + '/resume-comparison', json={**query, 'text': text.replace('软件工程', '计算机科学')})
    assert any(row['label'] == '专业' and row['status'] == 'matches' for row in draft.json()['rows'])
    assert client.get('/api/v1/materials').json()[0]['text'] == text

    saved = client.patch(path, json={**payload, **query})
    assert saved.status_code == 200 and saved.json()['resume_version_id'] == version['id']
    content['education'][0]['major'] = '软件工程'
    new_version = client.patch(f"/api/v1/resume-versions/{version['id']}", json={'name': '新版', 'content': content})
    assert new_version.status_code == 201 and new_version.json()['id'] != version['id']
    item = client.get('/api/v1/materials').json()[0]
    assert item['resume_version_id'] == version['id']
    assert client.post(path + '/resume-comparison', json=query).json() == comparison.json()
    assert client.patch(path, json={**payload, **query}).status_code == 409
    legacy_save = client.patch(path, json={**payload, 'revision': item['revision']})
    assert legacy_save.json()['resume_version_id'] == version['id']

    client.post('/api/v1/auth/logout')
    assert client.post('/api/v1/auth/register', json={'username': 'other-student', 'password': 'ocr-password-123'}).status_code == 201
    other = client.post('/api/v1/materials', files={'file': ('other.png', image_bytes(), 'image/png')}).json()
    other_path = f"/api/v1/materials/{other['id']}"
    assert client.post(path + '/resume-comparison', json=query).status_code == 404
    assert client.post(other_path + '/resume-comparison', json=query).status_code == 404
    assert client.patch(other_path, json={**payload, **query, 'revision': other['revision']}).status_code == 404

    client.post('/api/v1/auth/logout')
    assert client.post('/api/v1/auth/login', json={'username': 'ocr-student', 'password': 'ocr-password-123'}).status_code == 200
    assert client.delete(f"/api/v1/resumes/{version['resume_id']}").status_code == 204
    item = client.get('/api/v1/materials').json()[0]
    assert item['id'] == saved.json()['id']
    assert client.get(path + '/file').status_code == 200
    assert client.post(path + '/resume-comparison', json=query).status_code == 404
    cleared = client.patch(path, json={**payload, 'revision': item['revision'], 'resume_version_id': None})
    assert cleared.status_code == 200 and cleared.json().get('resume_version_id') is None


def test_material_upload_auto_fills_grounded_fields_and_respects_manual_corrections(client, monkeypatch):
    quote = '林同学毕业于测试大学软件工程专业。'
    date_quote = '毕业时间为2026年6月20日。'
    text = f'姓名：林同学\n{quote}\n{date_quote}\n本科\n硕士'
    monkeypatch.setattr(ocr, 'recognize', lambda raw: {'text': text, 'lines': [{'text': quote, 'confidence': .97}]})
    config = llm.ModelConfig('deepseek', 'test-model', 'http://localhost', 'test-key')
    monkeypatch.setattr(llm, 'resolve', lambda: config)
    requests = []

    def generate(schema, task, context, model):
        assert '就业材料' in task and config == model
        requests.append(context)
        return schema.model_validate({'fields': [
            {'label': '毕业院校', 'value': '测试大学', 'source': quote},
            {'label': '专业', 'value': '软件工程', 'source': quote},
            {'label': '毕业日期', 'value': '2026年6月20日', 'source': date_quote},
            {'label': '姓名', 'value': '测试大学', 'source': quote},
            {'label': '学历层次', 'value': '本科', 'source': '本科'},
            {'label': '学历层次', 'value': '硕士', 'source': '硕士'},
            {'label': '编号', 'value': 'INCORRECT-001', 'source': '证书编号为INCORRECT-001'},
            {'label': '岗位', 'value': '软件工程', 'source': quote},
        ]})

    monkeypatch.setattr(llm, 'generate', generate)
    raw = image_bytes()
    uploaded = client.post('/api/v1/materials', data={'category': 'education'},
                           files={'file': ('education.png', raw, 'image/png')})
    assert uploaded.status_code == 201, uploaded.text
    item = uploaded.json()
    assert requests == [{'category': 'education', 'material_text': text}]
    assert item['text'] == text and item['status'] == 'needs_confirmation'
    assert item['ai_status']['status'] == 'completed'
    observed = {field['label']: field for field in item['fields']}
    assert set(observed) == {'姓名', '毕业院校', '专业', '毕业日期'}
    assert observed['姓名']['value'] == '林同学' and 'method' not in observed['姓名']
    assert observed['专业'] == {'label': '专业', 'value': '软件工程', 'source': quote, 'method': 'ai'}
    assert next(check for check in item['checks'] if check['label'] == '专业')['status'] == 'recognized'
    assert client.get(f"/api/v1/materials/{item['id']}/file").content == raw

    version = {'content': {'personal': {'name': '林同学'}, 'education': [
        {'organization': '测试大学', 'major': '计算机科学'},
    ]}}
    result = materials.compare_with_resume(text, 'education', version, item['ai_fields'])
    major = next(row for row in result['rows'] if row['label'] == '专业')
    assert major['status'] == 'differs' and major['sources'] == [quote]

    corrected = text.replace(date_quote, '') + '\n专业：计算机科学'
    saved = client.patch(f"/api/v1/materials/{item['id']}", json={
        'name': '学历材料', 'text': corrected, 'category': 'education', 'revision': item['revision'],
    })
    assert saved.status_code == 200
    material = client.get('/api/v1/materials').json()[0]
    assert material['status'] == 'confirmed' and material['text'] == corrected
    assert [field['label'] for field in material['ai_fields']] == ['毕业院校']
    assert material['extraction_pages'] == item['extraction_pages']
    assert len(requests) == 1


def test_material_model_failure_saves_ocr_and_allows_owner_to_retry(client, monkeypatch):
    text = '姓名：林同学\n林同学取得资格证书。'
    monkeypatch.setattr(ocr, 'recognize', lambda raw: {'text': text, 'lines': []})
    monkeypatch.setattr(llm, 'resolve', lambda: llm.ModelConfig('deepseek', 'test-model', 'http://localhost'))
    attempts = []

    def generate(schema, task, context, model):
        attempts.append(context)
        if len(attempts) == 1:
            raise llm.ModelError('timeout', '模型服务响应超时。', 504)
        return schema.model_validate({'fields': [
            {'label': '材料名称', 'value': '资格证书', 'source': '林同学取得资格证书。'},
        ]})

    monkeypatch.setattr(llm, 'generate', generate)
    response = client.post('/api/v1/materials', data={'category': 'certificate'},
                           files={'file': ('certificate.png', image_bytes(), 'image/png')})
    assert response.status_code == 201
    item = response.json()
    assert item['ai_status']['code'] == 'timeout' and item['status'] == 'needs_confirmation'
    assert item['text'] == text and [field['label'] for field in item['fields']] == ['姓名']
    path = f"/api/v1/materials/{item['id']}/autofill"
    body = {'revision': item['revision']}
    retried = client.post(path, json=body)
    assert retried.status_code == 200 and retried.json()['ai_status']['status'] == 'completed'
    assert retried.json()['ai_fields'][0]['value'] == '资格证书'
    assert client.post(path, json=body).status_code == 409
    client.post('/api/v1/auth/logout')
    assert client.post('/api/v1/auth/register', json={'username': 'other-fill', 'password': 'ocr-password-123'}).status_code == 201
    assert client.post(path, json={'revision': retried.json()['revision']}).status_code == 404
    assert len(attempts) == 2
