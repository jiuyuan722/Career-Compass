"""材料模块：识别材料字段、生成核对项并与简历比较。"""
import re
from datetime import date
from unicodedata import normalize

from pydantic import BaseModel, ConfigDict, Field

from app.integrations import llm
from app.modules.resumes import content as resume_content

LABELS = {
    '姓名': r'(?:姓名|持证人|学生姓名|获奖人)',
    '单位或机构': r'(?:单位或机构|单位名称|用人单位|实习单位|颁发机构|发证机构|主办单位|授予单位|学校名称)',
    '毕业院校': r'(?:毕业院校|毕业学校|院校名称)',
    '学历层次': r'(?:学历层次|学历)',
    '专业': r'(?:专业|所学专业)',
    '材料名称': r'(?:证书名称|材料名称|协议名称|奖项名称|赛事名称|培训名称)',
    '日期': r'(?:签订日期|发证日期|颁发日期|获奖日期|取得日期|取得时间|出具日期|毕业日期|毕业时间|有效期|日期)',
    '编号': r'(?:证书编号|毕业证书编号|协议编号|证件编号|编号)',
    '岗位': r'(?:实习岗位|岗位|职位)',
    '实习时间': r'(?:实习时间|实习起止时间|实习期限)',
    '开始日期': r'(?:开始日期|实习开始日期|开始时间|实习开始时间)',
    '结束日期': r'(?:结束日期|实习结束日期|结束时间|实习结束时间)',
    '奖项等级': r'(?:获奖等级|奖项等级)',
}

def fields(text):
    result = []
    for line in text.splitlines():
        for label, pattern in LABELS.items():
            match = re.fullmatch(r'\s*' + pattern + r'\s*[:：]\s*(.{1,300}?)\s*', line)
            if match:
                result.append({'label': label, 'value': match.group(1), 'source': line})
    return result[:100]


def checks(text, category, observed=None):
    """依据可读文字和已识别字段生成核对项；这里不调用官方真伪查询服务。"""
    found = {field['label'] for field in (fields(text) if observed is None else observed)}
    requirements = {
        'education': [('姓名',), ('毕业院校', '单位或机构'), ('学历层次',), ('专业',)],
        'certificate': [('姓名',), ('材料名称',), ('单位或机构',)],
        'internship': [('姓名',), ('单位或机构',), ('岗位',), ('实习时间', '开始日期')],
    }.get(category, [('姓名',)])
    result = []
    for alternatives in requirements:
        present = bool(found.intersection(alternatives))
        result.append({'label': alternatives[0], 'status': 'recognized' if present else 'needs_confirmation',
                       'message': '已识别，需对照原件核对' if present else '未识别到明确标注，请对照原件确认'})
    if category == 'internship' and '开始日期' in found and '实习时间' not in found:
        result.append({'label': '结束日期', 'status': 'recognized' if '结束日期' in found else 'needs_confirmation',
                       'message': '已识别，需对照原件核对' if '结束日期' in found else '未识别到结束日期，请对照原件确认'})
    return result


# Each section has an identifying field followed by fields that may differ.
RESUME_FIELDS = {
    'education': ('education', (
        ('毕业院校', 'organization'), ('学历层次', 'degree'), ('专业', 'major'), ('毕业日期', 'end'),
    )),
    'certificate': ('certificates', (
        ('材料名称', 'title'), ('单位或机构', 'organization'), ('取得日期', 'start'),
    )),
    'internship': ('work', (
        ('单位或机构', 'organization'), ('岗位', 'role'), ('开始日期', 'start'), ('结束日期', 'end'),
    )),
}
DATE_FIELDS = {'毕业日期', '取得日期', '开始日期', '结束日期'}
DATE_SOURCE_LABELS = {
    '毕业日期': '毕业日期', '毕业时间': '毕业日期',
    '取得日期': '取得日期', '取得时间': '取得日期', '获奖日期': '取得日期',
    '发证日期': '发证日期', '颁发日期': '发证日期', '出具日期': '出具日期',
}
AI_FIELDS = {
    'education': ('姓名', '毕业院校', '学历层次', '专业', '毕业日期', '编号'),
    'certificate': ('姓名', '材料名称', '单位或机构', '取得日期', '发证日期', '编号', '奖项等级'),
    'internship': ('姓名', '单位或机构', '岗位', '开始日期', '结束日期', '出具日期'),
    'agreement': ('姓名', '材料名称', '单位或机构', '编号'),
    'other': ('姓名', '材料名称', '单位或机构', '编号'),
}
RANGE_SEPARATOR = re.compile(r'\s*(?:至(?!今)|到|[~～–—]|\s[-－]\s|[-－](?=\d{4}))\s*')


class MaterialFieldCandidate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    label: str = Field(min_length=1, max_length=20)
    value: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=1, max_length=1000)


class MaterialFillOutput(BaseModel):
    model_config = ConfigDict(extra='forbid', json_schema_extra={'example': {'fields': [
        {'label': '姓名', 'value': '张三', 'source': '兹证明张三通过相关考试。'},
    ]}})
    fields: list[MaterialFieldCandidate] = Field(default_factory=list, max_length=30)


def normalized(value):
    return ''.join(normalize('NFKC', value).split()).casefold()


def date_parts(value):
    value = normalized(value).rstrip('年月日').replace('年', '-').replace('月', '-')
    match = re.fullmatch(r'(\d{4})(?:[-./](\d{1,2})(?:[-./](\d{1,2}))?)?', value)
    if not match:
        return ()
    parts = tuple(int(part) for part in match.groups() if part is not None)
    try:
        date(*(parts + (1,) * (3 - len(parts))))
    except ValueError:
        return ()
    return parts


def compare_value(label, material_value, resume_value):
    """对姓名、机构等规范化比较，日期按双方共同具备的精度比较。"""
    if label in DATE_FIELDS:
        left, right = date_parts(material_value), date_parts(resume_value)
        if not left or not right:
            return None
        precision = min(len(left), len(right))
        return left[:precision] == right[:precision]
    return normalized(material_value) == normalized(resume_value)


def comparison_values(observed):
    result = {}

    def add(label, value, source):
        key = (date_parts(value) if label in DATE_FIELDS else ()) or normalized(value)
        if key:
            result.setdefault(label, {}).setdefault(key, (value, source))

    for field in observed:
        label, value, source = field['label'], field['value'], field['source']
        source_label = re.split(r'[:：]', source, maxsplit=1)[0].strip()
        if label == '日期':
            date_label = DATE_SOURCE_LABELS.get(source_label)
            if date_label:
                add(date_label, value, source)
        elif label == '实习时间':
            parts = RANGE_SEPARATOR.split(value, maxsplit=1)
            if len(parts) == 2 and date_parts(parts[0]) and (date_parts(parts[1]) or normalized(parts[1]) == '至今'):
                add('开始日期', parts[0], source)
                add('结束日期', parts[1], source)
        else:
            add(label, value, source)
            if source_label == '学校名称':
                add('毕业院校', value, source)
    return {label: list(values.values()) for label, values in result.items()}


def missing_fields(category, observed):
    present = {field['label'] for field in observed} | comparison_values(observed).keys()
    return [label for label in AI_FIELDS.get(category, AI_FIELDS['other']) if label not in present]


def grounded_supplements(text, category, candidates, baseline):
    """只接收有连续原文依据的补充字段，拒绝模型编造和字段含义错配。"""
    if not candidates:
        return []
    allowed = set(missing_fields(category, baseline))
    found = {}
    for field in candidates:
        label, source = field['label'], field['source'].strip()
        if label not in allowed or not source:
            continue
        span = resume_content.source_span(field['value'], source, text)
        if span is None:
            continue
        value = text[span[0]:span[1]]
        if label in DATE_FIELDS | {'发证日期', '出具日期'} and not date_parts(value):
            if label != '结束日期' or normalized(value) != '至今':
                continue
        found.setdefault(label, {}).setdefault(normalized(value), {
            'label': label, 'value': value, 'source': source, 'method': 'ai',
        })
    return [next(iter(values.values())) for values in found.values() if len(values) == 1]


def review_fields(text, category, candidates=()):
    baseline = fields(text)
    return baseline + grounded_supplements(text, category, candidates, baseline)


def autofill(text, category, previous=()):
    """使用模型补充基础规则未完整识别的材料字段，并返回模型处理状态。"""
    baseline = fields(text)
    existing = grounded_supplements(text, category, previous, baseline)
    observed = baseline + existing
    missing = missing_fields(category, observed)
    if not missing:
        return existing, {'status': 'completed', 'message': '可填充的字段已齐全。'}
    try:
        config = llm.resolve()
        output = llm.generate(
            MaterialFillOutput,
            '从就业材料识别文字中补充以下字段：' + '、'.join(missing) + '。'
            '只提取所选材料类型对应的事实。source为包含value的连续原文，value只复制原文。'
            '姓名仅指学生或持证人，不填写签发人。区分毕业、取得、发证、出具与实习起止日期。'
            '来源不清、出现冲突或材料缺失时省略该字段。不判断真实性。',
            {'category': category, 'material_text': text}, config,
        )
    except llm.ModelError as error:
        return existing, {'status': 'fallback', 'code': error.code, 'message': error.message}
    additional = grounded_supplements(text, category, [field.model_dump() for field in output.fields], observed)
    status = {'status': 'completed', 'message': 'AI 填充完成，请核对补充字段。'} if additional else {
        'status': 'empty', 'message': 'AI 未找到可引用原文的补充字段。',
    }
    return existing + additional, {**status, **config.metadata()}


def comparison_row(label, candidates, resume_value):
    if not resume_value.strip():
        resume_value = ''
    values = [value for value, _ in candidates]
    equal = compare_value(label, values[0], resume_value) if len(values) == 1 and resume_value else None
    message = ''
    if not values:
        message = '材料中未识别到该字段'
    elif len(values) > 1:
        message = '材料中识别到多个值，请对照原件确认'
    elif not resume_value:
        message = '简历未填写该字段'
    elif equal is None:
        message = '日期格式或范围需人工核对'
    elif equal and label in DATE_FIELDS and len(date_parts(values[0])) != len(date_parts(resume_value)):
        message = '已对照双方都有填写的日期部分'
    status = 'needs_review' if equal is None else 'matches' if equal else 'differs'
    return {'label': label, 'status': status, 'material_values': values, 'resume_value': resume_value,
            'sources': list(dict.fromkeys(source for _, source in candidates)), 'message': message}


def matching_entry(entries, values, spec):
    label, key = spec[0]
    anchors = values.get(label, [])
    if len(anchors) != 1:
        return None, f'材料中未识别到唯一的{label}，请人工核对对应经历。'
    matches = [entry for entry in entries if compare_value(label, anchors[0][0], entry.get(key, ''))]
    if not matches:
        return None, f'简历中未找到与该{label}对应的经历，请人工核对。'
    if len(matches) == 1:
        return matches[0], ''

    # Other explicitly identified fields must agree on a unique match.
    remaining = set(range(len(matches)))
    for label, key in spec[1:]:
        candidates = values.get(label, [])
        if len(candidates) != 1:
            continue
        supported = {index for index, entry in enumerate(matches)
                     if entry.get(key) and compare_value(label, candidates[0][0], entry[key])}
        if supported:
            remaining.intersection_update(supported)
    if len(remaining) == 1:
        return matches[remaining.pop()], ''
    return None, '简历中有多条可能对应的经历，请人工核对。'


def compare_with_resume(text, category, version, candidates=()):
    """按材料类别定位简历中的对应信息，分别返回一致、差异和需人工核对状态。"""
    values = comparison_values(review_fields(text, category, candidates))
    content = version.get('content')
    if not content:
        content, _ = resume_content.parse(version['text'])
    rows = [comparison_row('姓名', values.get('姓名', []), content.get('personal', {}).get('name', ''))]
    message = ''
    if category in RESUME_FIELDS:
        section, spec = RESUME_FIELDS[category]
        entry, message = matching_entry(content.get(section, []), values, spec)
        if entry is not None:
            rows.extend(comparison_row(label, values.get(label, []), entry.get(key, '')) for label, key in spec)
    return {'rows': rows, 'message': message}
