from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import tempfile
import io
import olefile

from test_main import client, app, register

FIXTURE = Path(__file__).parent / 'fixtures/legacy-resume.doc'


def test_genuine_chinese_doc_imports_text_tables_and_retains_original(client):
    register(client)
    raw = FIXTURE.read_bytes()
    response = client.post('/api/v1/resumes', files={'file': ('旧版简历.DOC', raw, 'application/msword')})
    assert response.status_code == 201, response.text
    resume = response.json()
    version = resume['versions'][0]
    assert version['parse_error'] is None
    assert '中文测试' in version['source_text']
    assert '测试大学' in version['source_text']
    assert '软件工程' in version['source_text']
    assert version['content']['personal']['name'] == '中文测试'
    assert client.get('/api/v1/resumes/' + resume['id'] + '/file').content == raw


def test_doc_validation_and_material_scope(client):
    register(client)
    response = client.post('/api/v1/resumes', files={'file': ('fake.doc', b'not a Word file', 'application/msword')})
    assert response.status_code == 415
    assert client.post('/api/v1/materials', files={'file': ('resume.doc', FIXTURE.read_bytes(), 'application/msword')}).status_code == 415


def test_ole_stream_names_alone_do_not_make_a_valid_word_document(client):
    register(client)
    buffer = io.BytesIO(FIXTURE.read_bytes())
    with olefile.OleFileIO(buffer, write_mode=True) as document:
        original = document.openstream('WordDocument').read()
        document.write_stream('WordDocument', b'\x00' * len(original))
    response = client.post('/api/v1/resumes', files={'file': ('pretend.doc', buffer.getvalue(), 'application/msword')})
    assert response.status_code == 415, response.text
    assert client.get('/api/v1/resumes').json() == []


def test_missing_converter_preserves_a_recoverable_original(client, monkeypatch, tmp_path):
    register(client)
    monkeypatch.setenv('LIBREOFFICE_PATH', str(tmp_path / 'missing-converter'))
    raw = FIXTURE.read_bytes()
    result = client.post('/api/v1/resumes', files={'file': ('resume.doc', raw, 'application/msword')})
    assert result.status_code == 201, result.text
    resume = result.json()
    assert resume['versions'][0]['status'] == 'parse_failed'
    assert '转换组件配置无效' in resume['versions'][0]['parse_error']
    assert client.get('/api/v1/resumes/' + resume['id'] + '/file').content == raw


def test_doc_conversion_deadline_cleans_up_its_temporary_directory(client, monkeypatch):
    register(client)
    monkeypatch.setenv('DOC_CONVERSION_TIMEOUT_SECONDS', '.1')
    root = Path(tempfile.gettempdir())
    before = set(root.glob('resume-doc-*'))
    response = client.post('/api/v1/resumes', files={'file': ('resume.doc', FIXTURE.read_bytes(), 'application/msword')})
    assert response.status_code == 201, response.text
    assert '转换超时' in response.json()['versions'][0]['parse_error']
    assert set(root.glob('resume-doc-*')) <= before


def test_simultaneous_doc_conversions_keep_their_text_separate(client):
    register(client)
    first = FIXTURE.read_bytes()
    second = first.replace('中文测试'.encode('utf-16-le'), '并行测试'.encode('utf-16-le'))
    assert second != first
    def upload(raw):
        response = client.post('/api/v1/resumes', files={'file': ('same-name.doc', raw, 'application/msword')})
        assert response.status_code == 201, response.text
        return response.json()['versions'][0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(upload, [first, second]))
    assert results[0]['parse_error'] is None and results[1]['parse_error'] is None
    assert '中文测试' in results[0]['source_text'] and '并行测试' not in results[0]['source_text']
    assert '并行测试' in results[1]['source_text'] and '中文测试' not in results[1]['source_text']
