import io
import socket
import pytest
import pymupdf
from PIL import Image
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app import documents, materials, ocr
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
