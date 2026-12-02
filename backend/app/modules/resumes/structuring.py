"""简历模块：处理上传、结构化、原位编辑和版本保存。"""
import re
from collections import Counter
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.integrations import documents, llm
from app.modules.jobs import roles as job_roles
from app.modules.resumes import content as resume_content
from app.modules.resumes.profile import parse_profile

PersonalKey = Literal['name', 'gender', 'birth_date', 'identity', 'phone', 'wechat', 'email', 'birthplace']
Section = Literal['education', 'work', 'projects', 'certificates', 'organizations', 'volunteering', 'skills']
EntryKey = Literal['title', 'organization', 'role', 'start', 'end', 'degree', 'major', 'description']


class Fact(BaseModel):
    model_config = ConfigDict(extra='forbid')
    value: str = Field(min_length=1, max_length=10000)
    quote: str = Field(min_length=1, max_length=16000)


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid')
    section: Section
    source: str = Field(min_length=1, max_length=16000)
    fields: dict[EntryKey, Fact]


class Intent(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source: str = Field(min_length=1, max_length=8000)
    positions: list[Fact] = Field(default_factory=list, max_length=20)
    locations: list[Fact] = Field(default_factory=list, max_length=20)
    categories: list[Fact] = Field(default_factory=list, max_length=3)
    min_salary: Fact | None = None


class Extraction(BaseModel):
    model_config = ConfigDict(extra='forbid', json_schema_extra={'example': {
        'personal': {'name': {'value': '张华', 'quote': '张华'}},
        'advantages': None, 'records': [{'section': 'education', 'source': '某大学 软件工程 本科', 'fields': {'organization': {'value': '某大学', 'quote': '某大学 软件工程 本科'}}}],
        'expectations': [],
    }})
    personal: dict[PersonalKey, Fact] = Field(default_factory=dict)
    advantages: Fact | None = None
    records: list[Record] = Field(default_factory=list, max_length=200)
    expectations: list[Intent] = Field(default_factory=list, max_length=5)


class AutofillResult(BaseModel):
    content: resume_content.ResumeContent
    content_evidence: dict[str, str]
    source_spans: dict[str, tuple[int, int]]
    source_ignored_spans: list[tuple[int, int]]
    suggested_expectations: list[dict]
    ai_status: dict


def grounded(fact, text, region=None):
    """核对字段引用是否来自连续原文，返回可用值及其原文位置。"""
    span = resume_content.source_span(fact.value, fact.quote, text, region) if fact else None
    return (fact.value.strip(), span) if span else None


def valid_date(value, month_required=False, ongoing=False):
    compact = ''.join(value.split())
    if ongoing and compact in {'至今', '现在'}:
        return True
    compact = compact.replace('年', '-').replace('月', '-').replace('日', '').rstrip('-')
    match = re.fullmatch(r'((?:19|20)\d{2})(?:[./-](\d{1,2}))?(?:[./-](\d{1,2}))?', compact)
    if not match or (month_required and not match[2]):
        return False
    try:
        date(int(match[1]), int(match[2] or 1), int(match[3] or 1))
        return True
    except ValueError:
        return False


def valid_entry_field(key, value, context):
    if key in {'start', 'end'}:
        return valid_date(value, ongoing=key == 'end')
    if key == 'degree':
        # A substring citation must not strip a qualification's completion status.
        qualifiers = ['在读', '未毕业', '肄业', '攻读', '在校', '预计', '应届']
        if any(word in context and word not in value for word in qualifiers):
            return False
        return bool(re.fullmatch(r'(?:博士|硕士|本科|学士|大专|专科|中专|高中)(?:研究生)?(?:[（(]?(?:在读|已毕业|肄业)[）)]?)?', ''.join(value.split())))
    return True


def intent_context(text, span, source):
    """The cited field must follow intent context, not a later history section."""
    start = text.index(source)
    prefix = text[start:span[0]]
    markers = list(re.finditer(r'期望|意向|求职|希望|目标岗位|工作性质', prefix))
    history = list(re.finditer(r'(?:^|\n)\s*(?:工作/实习经历|工作经历|实习经历|工作经验|项目经历|项目经验|教育经历|教育背景|岗位要求|任职要求|招聘要求)\s*[:：]?', prefix))
    return bool(markers and (not history or markers[-1].start() >= history[-1].end()))


def normalize_personal(key, value, quote):
    if key == 'email' and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
        return ''
    if key == 'phone':
        if not re.fullmatch(r'\+?[\d\s().-]{6,25}', value) or not 6 <= len(re.sub(r'\D', '', value)) <= 15:
            return ''
    if key == 'birth_date' and not valid_date(value, month_required=True):
        return ''
    if key == 'birthplace' and not any(label in quote for label in ['出生地', '籍贯']):
        return ''
    if key == 'gender':
        return {'男性': '男', '女性': '女'}.get(value, value) if value in {'男', '女', '男性', '女性', '不便透露'} else ''
    return value if len(value) <= 500 else ''


def normalized_role(value):
    compact = lambda text: ''.join(text.split()).casefold()
    for option in job_roles.catalogue(Counter()):
        if compact(value) in {compact(text) for text in [option['value'], option['label'], *option['aliases']]}:
            return option['value']
    matches = job_roles.role_ids({'title': value})
    return next(iter(matches)) if len(matches) == 1 else value


PROJECT_BOUNDARIES = {*resume_content.SECTIONS, '个人信息', '基本信息', '求职意向', '荣誉奖励', '获奖经历'}


def restore_project_descriptions(entries, base, text, evidence, spans):
    """Keep a literal baseline description only when its project title is unambiguous."""
    if any(not entry['title'] for entry in entries):
        return
    baseline_spans = base.get('source_spans', {})
    for source_entry in base['content']['projects']:
        source_prefix = 'projects.' + source_entry['id'] + '.'
        title_span = baseline_spans.get(source_prefix + 'title')
        description_span = baseline_spans.get(source_prefix + 'description')
        if not title_span or not description_span or description_span[1] - description_span[0] > 4000:
            continue
        matches = []
        for entry in entries:
            model_title = spans.get('projects.' + entry['id'] + '.title')
            if model_title and title_span[0] <= model_title[0] < model_title[1] <= title_span[1]:
                matches.append(entry)
        if len(matches) != 1 or matches[0]['description']:
            continue
        description = text[description_span[0]:description_span[1]]
        if any(line.strip().rstrip(':：') in PROJECT_BOUNDARIES for line in description.splitlines()):
            continue
        other_titles = [spans.get('projects.' + row['id'] + '.title') for row in entries if row is not matches[0]]
        if any(span and description_span[0] <= span[0] < description_span[1] for span in other_titles):
            continue
        entry = matches[0]
        path = 'projects.' + entry['id'] + '.description'
        entry['description'] = description
        spans[path] = description_span
        evidence[path] = description


def group_project_fragments(entries, sources, text, evidence, spans):
    """Attach adjacent description-only fragments using their literal source positions."""
    def field_spans(entry):
        prefix = 'projects.' + entry['id'] + '.'
        return [span for path, span in spans.items() if path.startswith(prefix)]

    grouped = []
    current = None
    for entry in sorted(entries, key=lambda row: min(span[0] for span in field_spans(row))):
        prefix = 'projects.' + entry['id'] + '.'
        fragment = spans.get(prefix + 'description')
        description_only = fragment and not any(value for key, value in entry.items() if key not in {'id', 'description'})
        if current and description_only:
            source_start, source_end = sources[entry['id']]
            unique_source = text.count(text[source_start:source_end]) == 1
            current_prefix = 'projects.' + current['id'] + '.'
            previous_end = max(span[1] for span in field_spans(current))
            gap = text[previous_end:fragment[0]]
            boundary = resume_content.DATE_RANGE.search(gap) or any(line.strip().rstrip(':：') in PROJECT_BOUNDARIES for line in gap.splitlines())
            adjacent = not gap.strip(' \t\r\n•●■▪◦·-–—\uf0b7')
            old_span = spans.get(current_prefix + 'description', fragment)
            merged_span = (min(old_span[0], fragment[0]), max(old_span[1], fragment[1]))
            if unique_source and not boundary and adjacent and merged_span[1] - merged_span[0] <= 4000:
                current['description'] = text[merged_span[0]:merged_span[1]]
                spans[current_prefix + 'description'] = merged_span
                evidence[current_prefix + 'description'] = current['description']
                for mapping in (spans, evidence):
                    for path in list(mapping):
                        if path.startswith(prefix):
                            del mapping[path]
                continue
        grouped.append(entry)
        current = entry if entry['title'] else None
    return grouped


def extract(text, base=None, config=None):
    """调用结构化模型后逐字段校验原文证据，构建内容、来源位置和未归类文本。"""
    base = base or documents.structure(text)
    config = config or llm.resolve()
    output = llm.generate(Extraction, '任务：简历字段抽取。每个value必须来自quote原文（只允许清理空白），quote必须连续原文。'
                          '经历按原文对应分组，source为该条完整连续来源，不混合不同经历。缺失字段省略；不推算年龄、身份、意愿，不编造个人优势。'
                          '每个项目只返回一条projects记录，项目下的多段描述和项目符号合并到同一description，不把每个描述段落拆成独立记录。'
                          '求职意向仅提取明确期望，不用历史工作地或历史职位代替。只提取原始薪资表述，不换算金额。', {'resume': text}, config)
    content = resume_content.ResumeContent.model_validate(base['content']).model_dump()
    evidence = dict(base.get('content_evidence', {}))
    spans = {}
    rejected = 0
    for key, value in content['personal'].items():
        if value and not normalize_personal(key, value, evidence.get('personal.' + key, '')):
            content['personal'][key] = ''
            rejected += 1
    for section in resume_content.SECTION_TITLES:
        for entry in content[section]:
            context = evidence.get(section + '.' + entry['id'], '')
            for key in ['start', 'end', 'degree']:
                if entry[key] and not valid_entry_field(key, entry[key], context):
                    entry[key] = ''
                    rejected += 1
    for key, fact in output.personal.items():
        found = grounded(fact, text)
        value = normalize_personal(key, found[0], fact.quote) if found else ''
        if value:
            content['personal'][key] = value
            evidence['personal.' + key] = fact.quote
            spans['personal.' + key] = found[1]
        else:
            rejected += 1
    if output.advantages:
        found = grounded(output.advantages, text)
        if found:
            content['advantages'] = found[0]
            evidence['advantages'] = output.advantages.quote
            spans['advantages'] = found[1]
        else:
            rejected += 1
    records, project_sources = {}, {}
    for record in output.records:
        if len(records.get(record.section, [])) >= 50 or record.source not in text or re.search(r'(?m)^\s*(岗位要求|任职要求|招聘要求)\s*[:：]?', record.source):
            rejected += 1
            continue
        entry = resume_content.Entry().model_dump()
        allowed = {'start', 'end', 'description'} | ({'organization', 'major', 'degree'} if record.section == 'education' else {'title', 'organization', 'role'})
        for key, fact in record.fields.items():
            found = grounded(fact, text, record.source)
            if key in allowed and found and len(found[0]) <= 4000 and valid_entry_field(key, found[0], record.source):
                entry[key] = found[0]
                path = record.section + '.' + entry['id'] + '.' + key
                spans[path] = found[1]
                evidence[path] = fact.quote
            else:
                rejected += 1
        if any(value for key, value in entry.items() if key != 'id'):
            records.setdefault(record.section, []).append(entry)
            if record.section == 'projects':
                start = text.index(record.source)
                project_sources[entry['id']] = (start, start + len(record.source))
    for section, entries in records.items():
        if section == 'projects':
            entries = group_project_fragments(entries, project_sources, text, evidence, spans)
            restore_project_descriptions(entries, base, text, evidence, spans)
        content[section] = entries
    suggestions, intent_spans = [], []
    for intent in output.expectations:
        if intent.source not in text or not any(word in intent.source for word in ['期望', '意向', '求职', '希望', '目标岗位']):
            rejected += 1
            continue
        filters = {}
        for key in ['positions', 'locations', 'categories']:
            values = []
            for fact in getattr(intent, key):
                found = grounded(fact, text, intent.source)
                if not found or not intent_context(text, found[1], intent.source):
                    rejected += 1
                    continue
                value = found[0]
                if key == 'positions':
                    value = normalized_role(value)
                elif key == 'locations':
                    value = value.removesuffix('市')
                else:
                    value = {'全职': 'full_time', '实习': 'internship', '兼职': 'part_time'}.get(value, '')
                if value:
                    values.append(value)
                    intent_spans.append(found[1])
            if values:
                filters[key] = list(dict.fromkeys(values))
        if intent.min_salary:
            found = grounded(intent.min_salary, text, intent.source)
            start = text.rfind('\n', 0, found[1][0]) + 1 if found else 0
            end = text.find('\n', found[1][1]) if found else 0
            line = text[start:end if end >= 0 else len(text)]
            period = intent.min_salary.quote if any(word in intent.min_salary.quote for word in ['月薪', '/月', '每月', '元/月']) else line
            monthly = any(word in period for word in ['月薪', '/月', '每月', '元/月']) and not any(word in period for word in ['年薪', '/年', '每年', '历史', '日薪', '时薪', '/天', '/日', '/小时', '每周'])
            if found and monthly and intent_context(text, found[1], intent.source):
                salary = parse_profile('期望月薪：' + found[0])['fields'].get('min_salary')
                if salary:
                    filters['min_salary'] = salary
                    intent_spans.append(found[1])
        if filters and filters not in suggestions:
            suggestions.append(filters)
    has_model_fields = bool(spans or intent_spans)
    # Compute the remainder from literal coverage, never from a model-written summary.
    for key, value in content['personal'].items():
        path = 'personal.' + key
        if value and path not in spans and evidence.get(path):
            found = grounded(Fact(value=value, quote=evidence[path].strip()), text)
            if found:
                spans[path] = found[1]
    for section in resume_content.SECTION_TITLES:
        for entry in content[section]:
            for key, value in entry.items():
                path = section + '.' + entry['id'] + '.' + key
                source = evidence.get(path) or evidence.get(section + '.' + entry['id'], '')
                if key != 'id' and value and path not in spans and source.strip():
                    found = grounded(Fact(value=value, quote=source.strip()), text)
                    if found:
                        spans[path] = found[1]
    if content['advantages'] and 'advantages' not in spans:
        found = grounded(Fact(value=content['advantages'], quote=content['advantages']), text)
        if found:
            spans['advantages'] = found[1]
    remaining = list(text)
    for start, end in [*spans.values(), *intent_spans]:
        remaining[start:end] = ' ' * (end - start)
    labels = [*resume_content.PERSONAL_LABELS, *resume_content.ENTRY_LABELS, '项目', '求职意向', '期望月薪', '最低月薪', '期望岗位', '意向城市', '工作性质']
    label_pattern = re.compile('(?:' + '|'.join(map(re.escape, sorted(labels, key=len, reverse=True))) + r')\s*[:：]')
    ignored = [(match.start(), match.end()) for match in label_pattern.finditer(text)]
    for match in re.finditer(r'(?m)^.*$', text):
        if match[0].strip().rstrip(':：') in {*resume_content.SECTIONS, '个人简历', '基本信息', '个人信息', '求职意向'}:
            ignored.append((match.start(), match.end()))
    other = []
    for line in ''.join(remaining).splitlines():
        line = label_pattern.sub('', line).strip(' \t:：|，,；;—–-~/·')
        if line and line not in resume_content.SECTIONS and line not in {'个人简历', '基本信息', '个人信息', '求职意向'}:
            other.append(line)
    content['other'] = '\n'.join(other)
    content = resume_content.ResumeContent.model_validate(content).model_dump()
    for index, span in enumerate(intent_spans):
        spans['expectations.' + str(index)] = span
    status = 'empty' if not has_model_fields else 'partial' if rejected else 'success'
    message = {'empty': '智能识别未能提取有效字段，已保留可用内容，请根据解析依据手动补充。', 'partial': '部分内容未能可靠识别，请根据解析依据核对并补充。', 'success': '智能填充已完成，请核对原文与填写结果。'}[status]
    return {**base, 'content': content, 'content_evidence': evidence, 'source_spans': spans, 'source_ignored_spans': ignored,
            'suggested_expectations': suggestions,
            'ai_status': {'status': status, 'code': 'no_fields' if status == 'empty' else '', **config.metadata(), 'schema_version': 'grounded-resume-v1', 'message': message, 'rejected_fields': rejected}}


def structure(text):
    """先建立基础结构，再尝试 DeepSeek 增强；模型失败时保留已提取内容和具体状态。"""
    base = documents.structure(text)
    if not text.strip():
        return {**base, 'ai_status': {'status': 'empty', 'message': '未提取到文字，可手动补充。'}}
    try:
        config = llm.resolve()
        if config.provider != 'deepseek':
            return {**base, 'ai_status': {'status': 'basic', 'message': '基础识别已完成，可核对并补充。'}}
        return extract(text, base, config)
    except llm.ModelError as error:
        reason = {'not_configured': '模型尚未配置', 'configuration': '模型配置无效', 'authentication': '模型服务认证失败', 'quota': '模型服务额度不足', 'rate_limited': '模型服务繁忙', 'timeout': '模型服务响应超时', 'empty_output': '模型未返回有效内容', 'invalid_output': '模型返回格式无效', 'incomplete_output': '模型输出不完整'}.get(error.code, '模型服务暂时不可用')
        return {**base, 'ai_status': {'status': 'not_configured' if error.code == 'not_configured' else 'fallback', 'code': error.code, 'message': reason + '。已保留可用内容，请根据解析依据手动补充。'}}
