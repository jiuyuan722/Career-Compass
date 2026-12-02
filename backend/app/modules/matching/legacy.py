"""Evidence-grounded business tasks using the shared structured model client."""
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.integrations import llm

SCORING_VERSION = 'evidence-weighted-v1'
PROMPT_VERSION = 'grounded-v2'
POINTS = {'满足': 1, '部分满足': .5, '缺失': 0, '信息不足': 0}
class Verdict(BaseModel):
    model_config = ConfigDict(extra='forbid')
    index: int
    status: Literal['满足', '部分满足', '缺失', '信息不足']
    evidence: str = Field(max_length=4000)
    explanation: str = Field(min_length=1, max_length=2000)
class MatchOutput(BaseModel):
    model_config = ConfigDict(json_schema_extra={'example': {'items': [{'index': 0, 'status': '满足', 'evidence': 'SQL', 'explanation': '原文明确包含技能'}]}})
    items: list[Verdict]
class Advice(BaseModel):
    evidence: str = Field(min_length=1, max_length=4000)
    advice: str = Field(min_length=1, max_length=2000)
class DiagnosticOutput(BaseModel):
    model_config = ConfigDict(json_schema_extra={'example': {'suggestions': [{'evidence': 'SQL', 'advice': '补充真实项目细节'}], 'rewrite_quotes': ['SQL']}})
    suggestions: list[Advice] = Field(max_length=20)
    rewrite_quotes: list[str] = Field(max_length=20)
class Questions(BaseModel):
    model_config = ConfigDict(json_schema_extra={'example': {'questions': ['请介绍项目目标。', '你采用了什么方法？', '如何验证结果？']}})
    questions: list[str] = Field(min_length=3, max_length=3)
class Feedback(BaseModel):
    model_config = ConfigDict(json_schema_extra={'example': {'clarity': 3, 'method': 3, 'result': 2, 'evidence': '通过SQL分析', 'suggestion': '补充验证方式', 'followup': '你如何验证结果？'}})
    clarity: int = Field(ge=0, le=4)
    method: int = Field(ge=0, le=4)
    result: int = Field(ge=0, le=4)
    evidence: str = Field(min_length=1)
    suggestion: str = Field(min_length=1, max_length=2000)
    followup: str = Field(min_length=1, max_length=500)
def metadata(mode, config=None):
    model = (config or llm.resolve()).metadata() if mode == 'model' else {'provider': 'rules', 'model': 'extractive-rules-v1'}
    return {'engine': mode, **model, 'prompt_version': PROMPT_VERSION, 'scoring_version': SCORING_VERSION}
def generate(schema, task, context, config=None):
    return llm.generate(schema, task, context, config)
def match_items(version, job, mode, config=None):
    text = version['text']
    verdicts = {}
    if mode == 'model':
        output = generate(MatchOutput, '逐项判断岗位要求。index从0开始，不可遗漏或重复。只有明确反向证据才判缺失；无证据判信息不足。', {'resume': text, 'requirements': job['requirements']}, config)
        if sorted(v.index for v in output.items) != list(range(len(job['requirements']))):
            raise HTTPException(502, '模型返回的要求索引不完整，本次结果未保存。')
        verdicts = {v.index: v for v in output.items}
    items = []
    for i, req in enumerate(job['requirements']):
        status, evidence, explanation = '信息不足', '', '未发现足够证据；这不代表你不具备该能力。'
        if mode == 'model':
            v = verdicts[i]
            if v.evidence and v.evidence in text:
                status, evidence, explanation = v.status, v.evidence, v.explanation
        elif req['label'].casefold() in text.casefold():
            line = next((e['content'] for e in version['evidence'] if req['label'].casefold() in e['content'].casefold()), text)
            status, evidence, explanation = '满足', line, '本地规则：确认文本包含完整要求表述；仅反映字面覆盖，请自行复核。'
        items.append({'requirement': req['label'], 'category': req['category'], 'required': req['required'], 'status': status, 'explanation': explanation, 'job_evidence': req['source'], 'resume_evidence': evidence})
    return items
def scores(items):
    def score(group):
        return round(100 * sum(POINTS[i['status']] * (2 if i['required'] else 1) for i in group) / sum(2 if i['required'] else 1 for i in group))
    dimensions = {c: score([i for i in items if i['category'] == c]) for c in sorted({i['category'] for i in items})}
    return score(items), dimensions, round(100 * sum(i['status'] != '信息不足' for i in items) / len(items))
def diagnosis(report, config=None):
    gaps = [i['requirement'] for i in report['items'] if i['status'] != '满足']
    evidence = list(dict.fromkeys(i['resume_evidence'] for i in report['items'] if i['resume_evidence']))
    suggestions = [f'核对“{g}”：如有相关经历，补充真实行动、方法和结果；没有则保留未知。' for g in gaps]
    engine = 'extractive-rules-v1'
    note = '此草稿为已确认事实的摘录，尚未写回简历。无相关证据时不生成改写。'
    if report.get('engine') == 'model':
        text = report['resume_snapshot']['text']
        output = generate(DiagnosticOutput, '结合岗位缺口给出建议。每条建议必须引用简历原文作为evidence。rewrite_quotes只能选取并重排原文连续片段，不得改写事实或添加数字。', {'resume': text, 'gaps': gaps, 'items': report['items']}, config)
        suggestions.extend(f'{item.advice}（依据：{item.evidence}）' for item in output.suggestions if item.evidence in text)
        evidence = [quote for quote in output.rewrite_quotes if quote.strip() and quote in text]
        engine = 'model-extractive'
        note = '模型整理建议；草稿仅选取和重排已确认原文，尚未写回简历。请复核建议是否适用。'
    return {'report_id': report['id'], 'keyword_gaps': gaps, 'suggestions': suggestions, 'rewrite_draft': '\n'.join(evidence), 'note': note, 'engine': engine}
def questions(job, version, mode, config=None):
    if mode == 'model':
        output = generate(Questions, '生成3道简洁中文面试题，围绕岗位要求及简历，不假定用户有未提及经历。', {'job': job, 'resume': version['text']}, config)
        if any(not q.strip() or len(q) > 500 for q in output.questions):
            raise HTTPException(502, '模型问题不符合长度约束。')
        return output.questions
    reqs = job['requirements']
    return [f"请结合真实经历，说明你对“{reqs[i % len(reqs)]['label']}”的理解、采用的方法和可验证结果。" for i in range(3)]
def feedback(answer, question, mode, config=None):
    if mode == 'model':
        result = generate(Feedback, '按0-4评分：clarity目标与结构；method方法和个人行动；result可验证结果。evidence引用回答连续原文。给出建议和一个澄清追问。', {'question': question, 'answer': answer}, config)
        if result.evidence not in answer:
            raise HTTPException(502, '模型反馈未引用回答原文，本次回答未推进，可重试。')
        data = result.model_dump()
    else:
        flags = [any(x in answer for x in ['目标', '背景', '问题']), any(x in answer for x in ['通过', '方法', '采用', '分析']), bool(re.search(r'\d|结果|验证|反馈', answer))]
        data = dict(zip(['clarity', 'method', 'result'], [4 if v else 0 for v in flags]))
        data.update(evidence=answer[:300], suggestion='本地规则只检查背景、方法和结果的表达线索，不评价专业能力。建议补充缺少的真实细节。', followup='请补充你个人采取的一个行动，以及如何验证结果。')
    data['score'] = round((data['clarity'] + data['method'] + data['result']) / 12 * 100)
    return data
