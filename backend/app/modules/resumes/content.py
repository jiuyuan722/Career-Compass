"""Editable resume sections, conservative extraction and current-content rendering."""
import re
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.modules.resumes.profile import COMMON_MAJORS


class Personal(BaseModel):
    model_config = ConfigDict(extra='forbid', str_max_length=500)
    name: str = ''
    gender: str = ''
    birth_date: str = ''
    identity: str = ''
    phone: str = ''
    wechat: str = ''
    email: str = ''
    birthplace: str = ''


class Entry(BaseModel):
    model_config = ConfigDict(extra='forbid', str_max_length=4000)
    id: str = Field(default_factory=lambda: str(uuid4()), max_length=100)
    title: str = ''
    organization: str = ''
    role: str = ''
    start: str = ''
    end: str = ''
    degree: str = ''
    major: str = ''
    description: str = ''


class ResumeContent(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = 1
    personal: Personal = Field(default_factory=Personal)
    advantages: str = Field(default='', max_length=10000)
    education: list[Entry] = Field(default_factory=list, max_length=50)
    work: list[Entry] = Field(default_factory=list, max_length=50)
    projects: list[Entry] = Field(default_factory=list, max_length=50)
    certificates: list[Entry] = Field(default_factory=list, max_length=50)
    organizations: list[Entry] = Field(default_factory=list, max_length=50)
    volunteering: list[Entry] = Field(default_factory=list, max_length=50)
    skills: list[Entry] = Field(default_factory=list, max_length=50)
    other: str = Field(default='', max_length=40000)


PERSONAL_LABELS = {'姓名': 'name', '性别': 'gender', '出生年月': 'birth_date', '出生日期': 'birth_date', '当前身份': 'identity', '身份': 'identity', '电话': 'phone', '手机': 'phone', '联系电话': 'phone', '手机号': 'phone', '微信': 'wechat', '微信号': 'wechat', '邮箱': 'email', '电子邮箱': 'email', '出生地': 'birthplace', '籍贯': 'birthplace'}
SECTIONS = {'个人优势': 'advantages', '自我评价': 'advantages', '个人简介': 'advantages', '教育经历': 'education', '教育背景': 'education', '学习经历': 'education', '工作/实习经历': 'work', '工作经历': 'work', '实习经历': 'work', '工作经验': 'work', '项目经历': 'projects', '项目经验': 'projects', '资格证书': 'certificates', '技能证书': 'certificates', '证书': 'certificates', '社团/组织经历': 'organizations', '社团经历': 'organizations', '组织经历': 'organizations', '校园经历': 'organizations', '志愿者经历': 'volunteering', '志愿经历': 'volunteering', '专业技能': 'skills', '技能特长': 'skills', '个人技能': 'skills'}
SECTION_TITLES = {'education': '教育经历', 'work': '工作/实习经历', 'projects': '项目经历', 'certificates': '资格证书', 'organizations': '社团/组织经历', 'volunteering': '志愿者经历', 'skills': '专业技能'}
ENTRY_LABELS = {'学校': 'organization', '院校': 'organization', '毕业院校': 'organization', '单位': 'organization', '公司': 'organization', '公司名称': 'organization', '机构': 'organization', '颁发机构': 'organization', '组织': 'organization', '社团': 'organization', '项目名称': 'title', '名称': 'title', '证书名称': 'title', '技能名称': 'title', '活动名称': 'title', '职位': 'role', '岗位': 'role', '角色': 'role', '项目角色': 'role', '专业': 'major', '所学专业': 'major', '学历': 'degree', '学位': 'degree', '开始时间': 'start', '结束时间': 'end', '取得时间': 'start', '时间': 'dates', '起止时间': 'dates', '经历描述': 'description', '项目描述': 'description', '工作内容': 'description', '描述': 'description', '经历': 'description'}
DATE_RANGE = re.compile(r'(?P<start>(?:19|20)\d{2}(?:[./-]\d{1,2})?)\s*(?:至|到|—|–|~|～|-)\s*(?P<end>至今|现在|(?:19|20)\d{2}(?:[./-]\d{1,2})?)')
PERSONAL_PATTERN = re.compile(r'(' + '|'.join(sorted(PERSONAL_LABELS, key=len, reverse=True)) + r')\s*[:：]\s*(.*?)(?=(?:' + '|'.join(PERSONAL_LABELS) + r')\s*[:：]|[|；;]|$)')


def parse(text):
    result = ResumeContent().model_dump()
    evidence = {}
    section = ''
    entry = None
    for raw in text.splitlines():
        line = raw.strip().lstrip('#•●■ ').strip()
        if not line:
            entry = None
            continue
        heading = line.rstrip(':：').strip()
        inline = re.match(r'^([^:：]{2,12})[:：]\s*(.*)$', line)
        if heading in SECTIONS or (inline and inline[1] in SECTIONS):
            section = SECTIONS.get(heading) or SECTIONS[inline[1]]
            entry = None
            if not inline or not inline[2]:
                continue
            line = inline[2]
            inline = re.match(r'^([^:：]{2,12})[:：]\s*(.*)$', line)
        elif heading in {'个人简历', '基本信息', '个人信息', '求职意向', '期望职位', '其他简历内容', '其他信息'}:
            section = ''
            entry = None
            continue
        elif heading in {'岗位要求', '任职要求', '招聘要求'}:
            section = ''
            entry = None
            result['other'] += ('\n' if result['other'] else '') + raw
            continue
        personal = list(PERSONAL_PATTERN.finditer(line)) if not section else []
        if personal:
            for match in personal:
                key = PERSONAL_LABELS[match[1]]
                if len(match[2]) <= 500 and not result['personal'][key]:
                    result['personal'][key] = match[2].strip()
                    evidence['personal.' + key] = raw
            remainder = PERSONAL_PATTERN.sub('', line).strip(' |；;')
            if remainder:
                result['other'] += ('\n' if result['other'] else '') + remainder
            continue
        if section == 'advantages':
            result['advantages'] += ('\n' if result['advantages'] else '') + line
        elif section in SECTION_TITLES:
            key = ENTRY_LABELS.get(inline[1]) if inline else None
            field_value = inline[2] if inline else line
            # A repeated named entry starts the next record even without blank lines.
            if entry and key in {'organization', 'title'} and entry[key] and field_value != entry[key]:
                entry = None
            dates = DATE_RANGE.search(line)
            if entry and dates and entry['start'] and not key:
                entry = None
            if entry is None:
                entry = Entry().model_dump()
                result[section].append(entry)
            if section == 'education' and not key and line in COMMON_MAJORS:
                key = 'major'
            elif section == 'education' and not key and re.fullmatch(r'(博士|硕士|本科|大专|中专|高中)(在读|已毕业)?', line):
                key = 'degree'
            if key == 'dates':
                if dates:
                    entry['start'], entry['end'] = dates['start'], dates['end']
                else:
                    entry['start'] = field_value
            elif key and key != 'description':
                entry[key] = field_value
            else:
                value = field_value if key == 'description' else line
                if dates:
                    entry['start'], entry['end'] = dates['start'], dates['end']
                    value = (line[:dates.start()] + line[dates.end():]).strip(' |，,\t')
                if not key and value and not entry['title'] and section in {'projects', 'certificates', 'skills'}:
                    entry['title'] = value
                elif not key and value and not entry['organization'] and section in {'education', 'work', 'organizations'}:
                    entry['organization'] = value
                elif value:
                    entry['description'] += ('\n' if entry['description'] else '') + value
            evidence[section + '.' + entry['id']] = evidence.get(section + '.' + entry['id'], '') + raw + '\n'
        else:
            result['other'] += ('\n' if result['other'] else '') + raw
    # Oversized/ambiguous source remains editable rather than failing the upload.
    try:
        return ResumeContent.model_validate(result).model_dump(), evidence
    except ValueError:
        return ResumeContent(other=text).model_dump(), {}


def render(content):
    data = content.model_dump() if isinstance(content, ResumeContent) else ResumeContent.model_validate(content).model_dump()
    blocks = []
    labels = {'name': '姓名', 'gender': '性别', 'birth_date': '出生年月', 'identity': '当前身份', 'phone': '电话', 'wechat': '微信', 'email': '邮箱', 'birthplace': '出生地'}
    blocks.extend(f'{labels[key]}：{value.strip()}' for key, value in data['personal'].items() if value.strip())
    if data['advantages'].strip():
        blocks.append('个人优势\n' + data['advantages'].strip())
    entry_labels = {'title': '名称', 'organization': '单位/学校', 'role': '角色', 'start': '开始时间', 'end': '结束时间', 'degree': '学历', 'major': '专业', 'description': '描述'}
    for section, title in SECTION_TITLES.items():
        for entry in data[section]:
            values = [f'{label}：{entry[key].strip()}' for key, label in entry_labels.items() if entry[key].strip()]
            if values:
                blocks.append(title + '\n' + '\n'.join(values))
    if data['other'].strip():
        blocks.append(data['other'].strip())
    return '\n\n'.join(blocks)


def source_span(value, quote, text, region=None):
    if not value.strip() or quote not in text or (region is not None and (region not in text or quote not in region)):
        return None
    chars = [(i, char) for i, char in enumerate(quote) if not char.isspace()]
    needle = ''.join(value.split())
    start = ''.join(char for _, char in chars).find(needle)
    if start < 0:
        return None
    offset = text.index(region) + region.index(quote) if region is not None else text.index(quote)
    return (offset + chars[start][0], offset + chars[start + len(needle) - 1][0] + 1)


def provenance_spans(content, evidence, text):
    spans = {}
    fields = [('personal.' + key, value, evidence.get('personal.' + key, '')) for key, value in content['personal'].items()]
    fields.append(('advantages', content['advantages'], content['advantages']))
    for section in SECTION_TITLES:
        for entry in content[section]:
            for key, value in entry.items():
                if key != 'id':
                    path = section + '.' + entry['id'] + '.' + key
                    fields.append((path, value, evidence.get(path) or evidence.get(section + '.' + entry['id'], '')))
    for path, value, quote in fields:
        found = source_span(value, quote.strip(), text) if value and quote.strip() else None
        if found:
            spans[path] = found
    return spans
