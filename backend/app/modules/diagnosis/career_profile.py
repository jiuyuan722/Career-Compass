"""Generate evidence-linked career profiles from saved resume content.

Prompt adapted from career-ops-ui (server/lib/routes/orientation.mjs):
https://github.com/Fighter90/career-ops-ui/blob/35f4c5ea3efbf09c9e0f2c79a4854ada0d8f6bc3/server/lib/routes/orientation.mjs

MIT License

Copyright (c) 2026 Sergei Emelianov (Fighter90) <https://sergey-cv.com> and career-ops-ui contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.integrations import llm
from app.modules.resumes import content as resume_content

INSTRUCTIONS = (
    '你是职业定位分析师。仅根据给定简历经历，归纳有实际证据的职业优势，并推荐具体职业方向。'
    '使用简体中文。strengths 写材料反映的专业能力，directions 写值得探索的岗位或方向，'
    '每类最多三条，逐条简述理由并提供对应 source_id 及该条材料中的连续原文 quote。'
    '优先使用教育、工作、项目或技能材料，避免仅凭自我评价推断能力。'
    '不推断性格、年龄、性别，不编造测评得分或成就。证据不足时允许对应列表为空。'
)


class Finding(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

    title: str = Field(min_length=1, max_length=48)
    reason: str = Field(min_length=1, max_length=180)
    source_id: str = Field(min_length=1, max_length=32)
    quote: str = Field(min_length=1, max_length=180)


class CareerProfileOutput(BaseModel):
    strengths: list[Finding] = Field(max_length=3)
    directions: list[Finding] = Field(max_length=3)


class GroundedFinding(BaseModel):
    title: str
    reason: str
    source: str
    quote: str


class SavedCareerProfile(BaseModel):
    strengths: list[GroundedFinding]
    directions: list[GroundedFinding]


def resume_sources(version):
    content = version.get('content') or resume_content.parse(version.get('text', ''))[0]
    sources = {}
    fields = ('title', 'organization', 'role', 'degree', 'major', 'description')
    for section, label in resume_content.SECTION_TITLES.items():
        for index, entry in enumerate(content.get(section, [])[:12], 1):
            excerpts = [entry[field].strip()[:600] for field in fields if entry.get(field, '').strip()]
            if excerpts:
                sources[f'{section}-{index}'] = {'section': label, 'excerpts': excerpts}
    advantages = content.get('advantages', '').strip()
    if advantages:
        sources['advantages'] = {'section': '个人优势（自评）', 'excerpts': [advantages[:1200]]}
    return sources


def generate(version):
    sources = resume_sources(version)
    if not sources:
        raise HTTPException(409, '当前简历资料不足，请先补充技能、教育或经历。')
    output = llm.generate(CareerProfileOutput, INSTRUCTIONS, {'sources': sources})

    def grounded(items):
        findings = {}
        for item in items:
            source = sources.get(item.source_id)
            if source and any(item.quote in excerpt for excerpt in source['excerpts']):
                findings.setdefault(item.title, GroundedFinding(
                    title=item.title, reason=item.reason, source=source['section'], quote=item.quote,
                ))
        return list(findings.values())

    profile = SavedCareerProfile(strengths=grounded(output.strengths), directions=grounded(output.directions))
    if (output.strengths or output.directions) and not (profile.strengths or profile.directions):
        raise llm.ModelError('invalid_evidence', 'AI 画像未找到可核对的简历依据，请重试。')
    return profile.model_dump()
