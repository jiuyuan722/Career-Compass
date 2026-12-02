"""Evidence-bound, job-independent resume checks."""
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.integrations import llm

PRIORITIES = ('优先处理', '建议优化', '可选改进')
SECTIONS = {'education': '教育经历', 'work': '工作/实习经历', 'projects': '项目经历',
            'certificates': '资格证书', 'organizations': '社团/组织经历',
            'volunteering': '志愿者经历', 'skills': '专业技能'}


class Issue(BaseModel):
    model_config = ConfigDict(extra='forbid')
    @model_validator(mode='before')
    @classmethod
    def discard_explanatory_notes(cls, value):
        # These optional model comments are not part of the stored issue contract.
        if isinstance(value, dict):
            return {key: item for key, item in value.items()
                    if key not in {'priority_note', 'fact_to_confirm_note'}}
        return value
    priority: Literal['优先处理', '建议优化', '可选改进']
    category: Literal['行动与结果', '证据', '清晰度', '结构', '解析可读性']
    location: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=500)
    suggestion: str = Field(min_length=1, max_length=500)
    fact_to_confirm: str = Field(default='', max_length=300)


class Output(BaseModel):
    model_config = ConfigDict(extra='forbid', json_schema_extra={'example': {'issues': [{
        'priority': '建议优化', 'category': '行动与结果', 'location': '项目经历 / 数据分析',
        'quote': '参与数据分析', 'reason': '未说明个人采取的行动',
        'suggestion': '说明自己完成的具体步骤', 'fact_to_confirm': '实际负责的步骤'}]}})
    issues: list[Issue] = Field(max_length=30)


def _issue(priority, category, location, quote, reason, suggestion, fact=''):
    return Issue(priority=priority, category=category, location=location, quote=quote[:200],
                 reason=reason, suggestion=suggestion, fact_to_confirm=fact).model_dump()


def base_issues(version):
    text = version['text']
    content = version.get('content') or {}
    issues = []
    if version.get('parse_error'):
        issues.append(_issue('优先处理', '解析可读性', '文件解析', text[:120],
                             version['parse_error'], '核对识别文字与原文件，并补充缺失内容。'))
    for section in ('work', 'projects', 'education', 'certificates', 'organizations', 'volunteering'):
        for index, entry in enumerate(content.get(section, []), 1):
            title = next((value for value in (entry.get('title'), entry.get('organization'), entry.get('role'))
                          if isinstance(value, str) and value.strip() and value.strip() in text), '')
            if not title:
                continue
            location = f'{SECTIONS[section]} / 第 {index} 条'
            if section in {'work', 'projects'} and not entry.get('description', '').strip():
                issues.append(_issue('优先处理', '行动与结果', location, title,
                                     '这条经历没有描述个人工作内容。', '补充真实的个人行动、采用的方法和可验证结果。',
                                     '实际承担的工作及取得的结果'))
            start, end = entry.get('start', '').strip(), entry.get('end', '').strip()
            if start and end and re.fullmatch(r'(?:19|20)\d{2}[-./]\d{1,2}', start) and re.fullmatch(r'(?:19|20)\d{2}[-./]\d{1,2}', end):
                def month(value):
                    year, month_value = re.split(r'[-./]', value)
                    return int(year) * 12 + int(month_value)
                if month(end) < month(start):
                    issues.append(_issue('优先处理', '结构', location, title,
                                         '结束时间早于开始时间。', '核对并修正这条经历的起止时间。', '实际起止时间'))
    return issues


def diagnose(version, mode, config=None):
    text = version['text'].strip()
    if not text:
        raise HTTPException(409, version.get('parse_error') or '简历没有可读内容，请先补充。')
    issues = base_issues(version)
    if mode == 'model':
        task = ('只诊断这份简历本身，不分析岗位、求职期望或录用概率，不给总分或 ATS 分。'
                '检查行动与结果、证据、清晰度、结构及解析可读性；优先考虑实习和项目。'
                '每条问题必须给出位置、简历正文中的连续短原文、具体原因、修改建议和需要用户确认的事实。'
                '没有数字不等于无效；不编造数据、经历或技能，不把未写出解释成不会。'
                '同一根因合并，按影响优先处理；没有可确认的问题时返回空列表。'
                '严格按schema输出，不增加priority_note、fact_to_confirm_note或其他说明字段。')
        output = llm.generate(Output, task, {'resume': text, 'content': version.get('content', {}),
                                               'parse_error': version.get('parse_error')}, config)
        valid = [issue.model_dump() for issue in output.issues
                 if issue.quote == issue.quote.strip() and issue.quote in text and issue.fact_to_confirm.strip()]
        if output.issues and not valid:
            raise HTTPException(502, '诊断结果缺少可核对的简历原文，请重试。')
        issues.extend(valid)
    seen = set()
    ordered = []
    for issue in sorted(issues, key=lambda item: PRIORITIES.index(item['priority'])):
        key = (issue['location'], issue['quote'], issue['reason'])
        if key not in seen:
            ordered.append(issue)
            seen.add(key)
    return {'issues': ordered, 'mode': mode, 'note': '仅依据本次保存的简历内容；未呈现的信息不代表不具备。'}
