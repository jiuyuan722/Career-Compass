import pytest
import io
import pymupdf
from docx import Document
from fastapi.testclient import TestClient
from app.modules.resumes.profile import parse_profile
from app.main import create_app


def test_explicit_profile_has_evidence_and_missing_fields():
    text = '最高学历：本科\n所学专业：软件工程\n期望岗位：Java工程师、后端开发\n意向城市：郑州、北京\n工作性质：全职\n期望薪资：8k-12k/月\n意向行业：信息技术'
    profile = parse_profile(text)
    assert profile['fields'] == {'education': '本科', 'majors': ['软件工程'], 'positions': ['Java工程师', '后端开发'], 'locations': ['郑州', '北京'], 'categories': ['full_time'], 'min_salary': 8000, 'industries': ['信息技术']}
    assert not profile['missing_fields']
    assert all(source in text for source in profile['evidence'].values())


@pytest.mark.parametrize('text', [
    '工作经历：北京某公司\n负责本科招生系统\n薪资：12000元\n技能：Java SQL',
    '招聘要求学历：本科\n期望薪资：20万/年',
    '期望月薪：面议\n期望行业：不限',
])
def test_does_not_infer_preferences_from_history_requirements_or_negotiable_salary(text):
    profile = parse_profile(text)
    assert profile['fields'] == {}
    assert len(profile['missing_fields']) == 7


def test_inline_and_pdf_wrapped_labels():
    profile = parse_profile('学历：\n硕士\n专业：计算机科学；意向城市：上海 | 最低月薪：1.5万/月')
    assert profile['fields']['education'] == '硕士'
    assert profile['fields']['locations'] == ['上海']
    assert profile['fields']['min_salary'] == 15000


def test_education_table_without_labels_prefills_major_from_original_text():
    text = '个人简历\n教育背景\n2022.09-至今\n某师范大学\n计算机科学与技术\n■\n主修课程：数据结构、数据库系统原理\n项目经历\n完成 Java 项目'
    result = parse_profile(text)
    assert result['fields'] == {'majors': ['计算机科学与技术']}
    assert result['evidence']['majors'] == '计算机科学与技术'
    assert result['evidence']['majors'] in text


def test_table_labels_without_colons_and_spaced_label_characters():
    text = '基本信息\n学 历\n本科\n专 业 软件工程\n求职意向\n期望岗位 Java工程师\n意向城市\n郑州\n工作性质 全职\n最低月薪 8000元/月'
    result = parse_profile(text)
    assert result['fields'] == {'education': '本科', 'majors': ['软件工程'], 'positions': ['Java工程师'], 'locations': ['郑州'], 'categories': ['full_time'], 'min_salary': 8000}
    assert all(source in text for source in result['evidence'].values())
    assert parse_profile('学\t历：本科\n专　业：软件工程')['fields'] == {'education': '本科', 'majors': ['软件工程']}


@pytest.mark.parametrize('text', [
    '项目经历\n计算机科学与技术\n岗位要求\n专 业 软件工程\n学 历 本科',
    '教育背景\n主修课程：计算机科学与技术、软件工程\n项目经历\n软件工程',
    '教育背景\n熟悉软件工程开发流程\n工作经历\n计算机科学与技术',
    '期望岗位\n意向城市：郑州',
])
def test_unlabelled_major_is_limited_to_education_and_labels_do_not_consume_labels(text):
    result = parse_profile(text)
    assert 'majors' not in result['fields']
    assert 'education' not in result['fields']
    assert 'positions' not in result['fields']


def test_ambiguous_salary_and_requirement_sections_remain_unset():
    for text in ['期望薪资：200元/天', '期望薪资：30元/小时', '期望薪资：8000', '岗位要求：\n学历：本科\n专业：软件工程']:
        assert parse_profile(text)['fields'] == {}
    assert parse_profile('期望月薪：8,000元/月')['fields']['min_salary'] == 8000
    assert parse_profile('学历：本科（在读硕士）')['fields']['education'] == '本科'
    assert 'education' not in parse_profile('学历：硕士在读')['fields']


@pytest.mark.parametrize('kind', ['txt', 'pdf', 'docx'])
def test_upload_reparse_and_confirm_recompute_and_persist_profile(tmp_path, kind):
    app = create_app(f"sqlite:///{(tmp_path / 'profile.db').as_posix()}", tmp_path / 'files')
    with TestClient(app) as client:
        assert client.post('/api/v1/auth/register', json={'username': 'profile-user', 'password': 'test-password-123'}).status_code == 201
        text = '学历：本科\n意向城市：郑州'
        if kind == 'pdf':
            with pymupdf.open() as pdf:
                pdf.new_page().insert_text((72, 72), text, fontname='china-s')
                data, mime = pdf.tobytes(), 'application/pdf'
        elif kind == 'docx':
            document = Document()
            for line in text.splitlines():
                document.add_paragraph(line)
            output = io.BytesIO(); document.save(output)
            data, mime = output.getvalue(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        else:
            data, mime = text.encode(), 'text/plain'
        response = client.post('/api/v1/resumes', files={'file': (f'resume.{kind}', data, mime)})
        assert response.status_code == 201
        resume = response.json()
        version = resume['versions'][0]
        assert version['parsed_profile']['fields']['education'] == '本科'
        assert 'min_salary' in version['parsed_profile']['missing_fields']
        reparsed = client.post(f"/api/v1/resumes/{resume['id']}/reparse").json()
        assert reparsed['parsed_profile']['fields']['locations'] == ['郑州']
        confirmed = client.patch(f"/api/v1/resume-versions/{version['id']}", json={'name': '新简历', 'text': '学历：硕士\n意向城市：上海'}).json()
        assert confirmed['parsed_profile']['fields']['education'] == '硕士'
        restored = client.get('/api/v1/resumes').json()[0]
        assert restored['versions'][0]['parsed_profile'] == confirmed['parsed_profile']
