import io

from docx import Document
from docx.oxml import parse_xml
from docx.shared import Inches
import pytest

from test_main import app, client, register


MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
NAMESPACES = '''xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
    xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
    xmlns:v="urn:schemas-microsoft-com:vml"'''


def upload(client, document):
    stream = io.BytesIO()
    document.save(stream)
    response = client.post('/api/v1/resumes', files={'file': ('resume.docx', stream.getvalue(), MIME)})
    assert response.status_code == 201, response.text
    return response.json()['versions'][0]


def test_upload_extracts_textbox_once_from_compatibility_branches(client):
    register(client)
    document = Document()
    document.add_paragraph()._p.append(parse_xml(f'''<mc:AlternateContent {NAMESPACES}>
      <mc:Choice Requires="wps"><w:drawing><wps:txbx><w:txbxContent>
        <w:p><w:r><w:t>姓名：</w:t></w:r><w:r><w:t>合成测试</w:t></w:r></w:p>
        <w:p><w:r><w:t>个人优势：Java 项目开发</w:t></w:r></w:p>
      </w:txbxContent></wps:txbx></w:drawing></mc:Choice>
      <mc:Fallback><w:pict><v:textbox><w:txbxContent>
        <w:p><w:r><w:t>姓名：合成测试</w:t></w:r></w:p>
        <w:p><w:r><w:t>个人优势：Java 项目开发</w:t></w:r></w:p>
      </w:txbxContent></v:textbox></w:pict></mc:Fallback>
    </mc:AlternateContent>'''))
    version = upload(client, document)
    assert version['parse_error'] is None
    assert version['status'] == 'confirmed' and version['auto_saved'] is True
    assert version['text'] == '姓名：合成测试\n个人优势：Java 项目开发'
    assert version['source_text'] == version['text']
    assert version['content']['personal']['name'] == '合成测试'


@pytest.mark.parametrize('compatibility', [False, True])
def test_upload_reads_legacy_textbox_when_modern_branch_has_no_text(client, compatibility):
    register(client)
    legacy = '''<w:pict><v:textbox><w:txbxContent>
        <w:p><w:r><w:t>姓名：旧式测试</w:t></w:r></w:p>
      </w:txbxContent></v:textbox></w:pict>'''
    if compatibility:
        drawing = f'''<mc:AlternateContent {NAMESPACES}>
          <mc:Choice Requires="wps"><w:drawing/></mc:Choice>
          <mc:Fallback>{legacy}</mc:Fallback>
        </mc:AlternateContent>'''
    else:
        drawing = f'<w:r {NAMESPACES}>{legacy}</w:r>'
    document = Document()
    document.add_paragraph()._p.append(parse_xml(drawing))
    version = upload(client, document)
    assert version['parse_error'] is None
    assert version['text'] == '姓名：旧式测试'


def test_upload_keeps_paragraph_table_textbox_order_and_real_repeated_text(client):
    register(client)
    document = Document()
    paragraph = document.add_paragraph('姓名：合成测试')
    paragraph.paragraph_format.tab_stops.add_tab_stop(Inches(1))
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = 'Java'
    table.cell(0, 0).add_paragraph()._p.append(parse_xml(f'''<w:r {NAMESPACES}>
      <w:pict><v:textbox><w:txbxContent>
        <w:p><w:r><w:t>项目内容</w:t><w:tab/><w:t>Java</w:t><w:br/><w:t>完成开发</w:t></w:r></w:p>
      </w:txbxContent></v:textbox></w:pict>
    </w:r>'''))
    ending = document.add_paragraph('正文结尾')
    ending.paragraph_format.tab_stops.add_tab_stop(Inches(1))
    version = upload(client, document)
    assert version['parse_error'] is None
    assert [line for line in version['text'].splitlines() if line] == [
        '姓名：合成测试', 'Java', '项目内容\tJava', '完成开发', '正文结尾',
    ]
