import copy

from test_main import client, app, register


def test_uploaded_sections_can_be_edited_without_reviving_removed_source_text(client):
    register(client)
    source = '姓名：李明\n邮箱：li@example.com\n个人优势\n善于沟通\n教育经历\n学校：郑州大学\n专业：软件工程\n学历：本科\n时间：2020-2024\n项目经历\n项目名称：旧项目\n项目描述：使用 Java 构建旧系统\n其他备注'
    uploaded = client.post('/api/v1/resumes', files={'file': ('resume.txt', source.encode(), 'text/plain')}).json()
    draft = uploaded['versions'][0]
    content = copy.deepcopy(draft['content'])
    assert content['personal']['name'] == '李明'
    assert content['personal']['email'] == 'li@example.com'
    assert content['advantages'] == '善于沟通'
    assert content['education'][0]['organization'] == '郑州大学'
    assert content['projects'][0]['title'] == '旧项目'
    content['personal']['name'] = '李小明'
    content['projects'] = []
    content['other'] = '补充后的真实内容'
    saved = client.patch('/api/v1/resume-versions/' + draft['id'], json={'name': '核对版', 'content': content})
    assert saved.status_code == 201, saved.text
    result = saved.json()
    assert '李小明' in result['text'] and '郑州大学' in result['text']
    assert '旧项目' not in result['text'] and 'Java' not in result['text']
    assert result['source_text'] == source
    restored = client.get('/api/v1/resumes').json()[0]['versions']
    assert next(v for v in restored if v['id'] == result['id'])['content'] == content
    assert next(v for v in restored if v['id'] == draft['id']) == draft


def test_education_table_and_repeated_custom_sections_are_editable_on_upload(client):
    register(client)
    source = '姓名：张华 电话：13800000000\n教育背景\n2020.09-2024.06\n郑州大学\n计算机科学与技术\n本科\n2024.09-至今\n某大学\n专业：软件工程\n学历：硕士在读\n资格证书\n证书名称：英语六级\n颁发机构：考试中心\n证书名称：软件设计师\n社团经历\n社团：计算机协会\n角色：负责人\n志愿者经历\n活动名称：社区服务\n描述：参与志愿活动\n专业技能\n技能名称：Python\n描述：数据处理'
    response = client.post('/api/v1/resumes', files={'file': ('sections.txt', source.encode(), 'text/plain')})
    assert response.status_code == 201, response.text
    content = response.json()['versions'][0]['content']
    assert content['personal']['name'] == '张华'
    assert content['personal']['phone'] == '13800000000'
    assert len(content['education']) == 2
    assert content['education'][0]['organization'] == '郑州大学'
    assert content['education'][0]['major'] == '计算机科学与技术'
    assert content['education'][0]['degree'] == '本科'
    assert content['education'][1]['degree'] == '硕士在读'
    assert [row['title'] for row in content['certificates']] == ['英语六级', '软件设计师']
    assert content['organizations'][0]['organization'] == '计算机协会'
    assert content['volunteering'][0]['title'] == '社区服务'
    assert content['skills'][0]['title'] == 'Python'


def test_confirmation_uses_current_sections_and_keeps_history_idempotent(client):
    register(client)
    uploaded = client.post('/api/v1/resumes', files={'file': ('resume.txt', '个人优势\n原有内容'.encode(), 'text/plain')}).json()
    draft = uploaded['versions'][0]
    assert client.patch('/api/v1/resume-versions/' + draft['id'], json={'name': '空', 'content': {}}).status_code == 422
    content = copy.deepcopy(draft['content'])
    content['advantages'] = '真实的新内容'
    request = {'name': '确认', 'content': content, 'text': '不应成为当前内容的旧文本'}
    first = client.patch('/api/v1/resume-versions/' + draft['id'], json=request)
    assert first.status_code == 201, first.text
    assert first.json()['text'] == '个人优势\n真实的新内容'
    assert client.patch('/api/v1/resume-versions/' + draft['id'], json=request).json()['id'] == first.json()['id']
    assert len(client.get('/api/v1/resumes').json()[0]['versions']) == 2


def test_requirement_sections_stay_source_text_instead_of_becoming_personal_qualifications(client):
    register(client)
    source = '工作经历\n单位：某公司\n职位：开发\n岗位要求\n学历：硕士\n专业：软件工程'
    draft = client.post('/api/v1/resumes', files={'file': ('requirements.txt', source.encode(), 'text/plain')}).json()['versions'][0]
    assert draft['content']['work'][0]['degree'] == ''
    saved = client.patch('/api/v1/resume-versions/' + draft['id'], json={'name': '核对版', 'content': draft['content']}).json()
    assert 'education' not in saved['parsed_profile']['fields']
    assert '岗位要求' in saved['text']
