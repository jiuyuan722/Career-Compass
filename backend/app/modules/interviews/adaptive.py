"""Bounded state transitions for the AI interview experience."""
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.integrations import llm

INTERVIEW_VERSION = 'adaptive-v1'
SCORING_VERSION = 'provisional-expression-v1'
PROMPT_VERSION = 'adaptive-interview-v2'

INTERVIEW_MODULES = (
    '自我介绍与求职动机',
    '简历经历深挖',
    '岗位专业能力',
    '行为与通用能力',
    '情境与案例分析',
)


class QuestionDecision(BaseModel):
    model_config = ConfigDict(json_schema_extra={'example': {'action': 'ask', 'question': '你在项目中如何验证改进结果？', 'module': '简历经历深挖', 'topic': '项目成果验证'}})
    action: Literal['ask', 'finish']
    question: str = Field(default='', max_length=500)
    module: Literal['自我介绍与求职动机', '简历经历深挖', '岗位专业能力', '行为与通用能力', '情境与案例分析'] = '简历经历深挖'
    topic: str = Field(default='', max_length=120)


class Assessment(BaseModel):
    model_config = ConfigDict(json_schema_extra={'example': {'clarity': 3, 'method': 2, 'result': 2, 'evidence': '我使用 SQL 分析数据', 'suggestion': '说明如何验证结果', 'resume_gap_note': ''}})
    clarity: int = Field(ge=0, le=4)
    method: int = Field(ge=0, le=4)
    result: int = Field(ge=0, le=4)
    evidence: str = Field(min_length=1, max_length=1000)
    suggestion: str = Field(min_length=1, max_length=1000)
    resume_gap_note: str = Field(default='', max_length=500)


class CoachReview(BaseModel):
    model_config = ConfigDict(json_schema_extra={'example': {'strengths': ['能说明个人行动'], 'improvements': ['补充可验证结果'], 'suggestions': ['用真实数据说明结果']}})
    strengths: list[str] = Field(default_factory=list, max_length=3)
    improvements: list[str] = Field(default_factory=list, max_length=3)
    suggestions: list[str] = Field(default_factory=list, max_length=3)


def context(job, resume):
    content = resume.get('content') or {}
    data = {
        'job': {'title': job['title'], 'description': job['description'][:12000], 'requirements': job.get('requirements', [])},
        'resume': resume['text'][:16000],
        'resume_experiences': {key: content.get(key, []) for key in ('work', 'projects', 'certificates')},
    }
    def redact(value):
        if isinstance(value, str):
            value = re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '[邮箱已隐藏]', value)
            return re.sub(r'(?<!\d)1[3-9]\d{9}(?!\d)', '[电话已隐藏]', value)
        if isinstance(value, list):
            return [redact(item) for item in value]
        if isinstance(value, dict):
            return {key: redact(item) for key, item in value.items()}
        return value
    return redact(data)


def question_text(text):
    """Remove parenthetical coaching, retaining technical notation and constraints."""
    pattern = r'[（(]\s*(?:例如|比如|如|提示|参考答案|作答提示|回答提示|建议回答)[^（）()]*[）)]'
    previous = None
    while previous != text:
        previous = text
        text = re.sub(pattern, '', text)
    return re.sub(r'[ \t]+([，。？！,?!])', r'\1', text).strip()


def question(job, resume, turns, remaining_seconds, config, must_switch=False):
    history = [{'module': turn.get('module', ''), 'topic': turn['topic'], 'question': turn['question'], 'answer': turn['answer'][:1000], 'score': turn.get('feedback', {}).get('score')} for turn in turns[-6:]]
    task = ('你是模拟面试官，只与学生讨论目标岗位。根据岗位 JD、所选简历和历史回答提出一道具体中文问题，或在缺少有意义的新考察点时结束。时间仅供界面显示，不用于决定提问或结束。'
            '每道问题必须从以下五个模块中选择一个 module：自我介绍与求职动机、简历经历深挖、岗位专业能力、行为与通用能力、情境与案例分析。'
            '面试重心放在简历经历深挖和岗位专业能力；优先追问简历中真实写明的项目、实习、比赛或奖项，尤其是个人职责、专业方法、关键决策和可验证结果。'
            '项目经历归入简历经历深挖；当问题直接检验 JD 所需专业知识或技能时归入岗位专业能力。两者之外的模块仅在与岗位相关且有必要时穿插，不要求每场覆盖全部模块。'
            '简历未提及的经历不能假设存在；可以要求候选人说明相关能力，但不得假定其做过某个项目或实习。首题属于自我介绍与求职动机。'
            '上一回答若值得深入可继续，否则换考察点；不要机械地按低分追问。'
            '不同考察点用不同 topic；必须切换时不可继续上一 topic。首题必须 action=ask。'
            '不要以没有知识库的情况下无法核验的专业结论为唯一评价依据。'
            '提问采用自然简洁的面试官口吻，不添加括号中的举例、答案线索、候选清单或作答提示；必要技术名称和前提直接写入问题正文。')
    decision = llm.generate(QuestionDecision, task, {**context(job, resume), 'recent_turns': history,
                                                        'covered_topics': list(dict.fromkeys(t['topic'] for t in turns)),
                                                        'covered_modules': list(dict.fromkeys(t.get('module', '') for t in turns if t.get('module'))),
                                                        'must_switch_topic': must_switch}, config)
    if not turns and decision.action != 'ask':
        raise HTTPException(502, '模型未生成首道面试问题，请重试。')
    if decision.action == 'ask':
        if not decision.question.strip() or not decision.topic.strip():
            raise HTTPException(502, '模型未返回完整面试问题，请重试。')
        if must_switch and decision.topic.strip().casefold() == turns[-1]['topic'].strip().casefold():
            raise HTTPException(502, '模型未切换考察点，请重试当前回答。')
    decision.question = question_text(decision.question)
    return decision


def assess(answer, question_text, topic, job, resume, config):
    task = ('你是后台回答评估员，不向面试中的学生展示反馈。暂按表达线索给 clarity、method、result 各 0-4 的临时分数。'
            '只评价切题程度、个人行动、表达与可验证结果；缺少独立参考资料时不声称专业答案正确。'
            'evidence 必须是回答中的连续原文。若回答提及的经历未在简历中出现，仅在 resume_gap_note 中提醒用户确认，不据此扣分或判假。')
    result = llm.generate(Assessment, task, {**context(job, resume), 'question': question_text, 'topic': topic, 'answer': answer}, config)
    if result.evidence not in answer:
        raise HTTPException(502, '评估未能引用回答原文，本次回答未保存，请重试。')
    return {**result.model_dump(), 'score': round((result.clarity + result.method + result.result) / 12 * 100)}


def grade(score):
    if score >= 85:
        return '表现较好'
    if score >= 70:
        return '基本具备'
    if score >= 60:
        return '仍需练习'
    return '建议重点练习'


def summary(turns, job, resume, config, early_end):
    if not turns:
        return {'average': None, 'grade': '未评价', 'strengths': [], 'improvements': [],
                'suggestions': ['尚未回答任何问题，暂无可评价内容。'], 'early_end': early_end,
                'professional_note': '无已审核参考资料，专业内容正确性未核验。', 'scoring_note': '暂无评分。'}
    score = round(sum(turn['feedback']['score'] * turn['weight'] for turn in turns) / sum(turn['weight'] for turn in turns))
    review = llm.generate(CoachReview,
                          '你是面试后的复盘教练。只根据已回答的问题、回答与后台评估，总结优势、改进项与下一步练习建议。'
                          '不评价未考察的能力，不推断未写出的经历，不声称未核验的专业结论正确。',
                          {**context(job, resume), 'turns': turns, 'early_end': early_end}, config)
    return {'average': score, 'grade': grade(score), 'strengths': review.strengths,
            'improvements': review.improvements, 'suggestions': review.suggestions,
            'early_end': early_end, 'professional_note': '无已审核参考资料，专业内容正确性未核验。',
            'scoring_note': '分数采用临时表达线索规则；同一考察点连续低分时，后一次回答权重为 1.5。此分数不代表录用概率。'}


def repeated_low(turns, topic, score):
    return bool(turns and score < 60 and turns[-1]['feedback']['score'] < 60 and
                turns[-1]['topic'].strip().casefold() == topic.strip().casefold())
