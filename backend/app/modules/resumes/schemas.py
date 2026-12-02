"""简历模块：处理上传、结构化、原位编辑和版本保存。
接口数据结构在此定义，Pydantic 负责输入格式与字段约束校验。"""
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.modules.jobs.schemas import ExpectationSet
from app.modules.resumes.content import ResumeContent
from app.modules.resumes.content import render as render_resume


class ResumeText(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=40000)
    @field_validator('name', 'text')
    @classmethod
    def nonblank(cls, v):
        if not v.strip():
            raise ValueError('内容不能为空')
        return v.strip()

class ResumeConfirmation(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    text: str = Field(default='', max_length=40000)
    content: ResumeContent | None = None
    source_spans: dict[str, tuple[int, int]] | None = None
    content_evidence: dict[str, str] | None = None
    protected_paths: list[str] = Field(default_factory=list, max_length=1000)
    @model_validator(mode='after')
    def current_content(self):
        self.name = self.name.strip()
        self.text = render_resume(self.content) if self.content is not None else self.text.strip()
        if not self.name or not self.text or len(self.text) > 40000:
            raise ValueError('请填写简历名称和实际简历内容，内容不得超过 40,000 字')
        if self.content_evidence and (len(self.content_evidence) > 2000 or sum(len(key) + len(value) for key, value in self.content_evidence.items()) > 160000):
            raise ValueError('解析依据过大')
        if self.source_spans and (len(self.source_spans) > 4000 or any(len(key) > 200 or start < 0 or end <= start for key, (start, end) in self.source_spans.items())):
            raise ValueError('解析来源位置无效')
        if any(len(path) > 200 for path in self.protected_paths):
            raise ValueError('编辑标记无效')
        return self

class ResumeCompletion(BaseModel):
    request_id: UUID
    resume: ResumeConfirmation
    expectations: ExpectationSet | None = None

    @model_validator(mode='before')
    @classmethod
    def visible_content_only(cls, data):
        if isinstance(data, dict):
            resume = data.get('resume')
            if not isinstance(resume, dict) or not isinstance(resume.get('content'), dict):
                raise ValueError('请填写分区简历内容')
            data = {**data, 'resume': {**resume, 'content': {**resume['content'], 'other': ''}}}
        return data
