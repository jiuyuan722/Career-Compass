"""岗位模块：管理岗位浏览、个人目标、求职期望及摘要。
接口数据结构在此定义，Pydantic 负责输入格式与字段约束校验。"""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class Requirement(BaseModel):
    label: str = Field(min_length=1, max_length=2000)
    category: Literal['skill', 'experience', 'education', 'other'] = 'skill'
    required: bool = True
    source: str = Field(min_length=1, max_length=4000)

class JobInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    company: str = Field(default='', max_length=120)
    location: str = Field(default='', max_length=120)
    description: str = Field(min_length=1, max_length=20000)
    requirements: list[Requirement] | None = Field(default=None, max_length=30)
    confirmed: bool = False
    revision: int | None = None

class JobFilters(BaseModel):
    expectation_id: UUID | None = None
    expectation_ids: list[UUID] = Field(default_factory=list, max_length=5)
    locations: list[str] = Field(default_factory=list, max_length=50)
    positions: list[str] = Field(default_factory=list, max_length=50)
    categories: list[Literal['full_time', 'internship', 'part_time']] = Field(default_factory=list, max_length=3)
    industries: list[str] = Field(default_factory=list, max_length=50)
    job_functions: list[str] = Field(default_factory=list, max_length=50)
    majors: list[str] = Field(default_factory=list, max_length=50)
    location: str = Field(default='', max_length=120)
    category: Literal['all', 'full_time', 'internship', 'part_time'] = 'all'
    education: Literal['', '中专', '高中', '大专', '本科', '硕士', '博士'] = ''
    min_salary: int = Field(default=0, ge=0, le=1000000)
    keyword: str = Field(default='', max_length=120)
    industry: str = Field(default='', max_length=200)
    job_function: str = Field(default='', max_length=200)
    major: str = Field(default='', max_length=200)
    published_days: Literal[0, 3, 7, 30, 90] = 0
    @field_validator('locations', 'positions', 'industries', 'job_functions', 'majors')
    @classmethod
    def clean_choices(cls, values):
        if any(not value.strip() or len(value) > 200 for value in values):
            raise ValueError('选项不能为空或超过 200 字')
        return list(dict.fromkeys(value.strip() for value in values))
    @model_validator(mode='after')
    def no_conflicting_legacy_choices(self):
        if self.expectation_id and self.expectation_ids:
            raise ValueError('不能同时指定单组和多组期望')
        for plural, singular in [('locations', 'location'), ('categories', 'category'), ('industries', 'industry'), ('job_functions', 'job_function'), ('majors', 'major')]:
            if getattr(self, plural) and getattr(self, singular) not in ('', 'all'):
                raise ValueError('同一条件不能同时使用旧单值和新多选参数')
        return self

class ExpectationInput(BaseModel):
    filters: JobFilters = Field(default_factory=JobFilters)
    revision: int | None = None
    @model_validator(mode='after')
    def template_only(self):
        if self.filters.expectation_id or self.filters.expectation_ids or self.filters.keyword.strip():
            raise ValueError('期望只保存筛选条件，不绑定其他期望或搜索关键词')
        return self

class ExpectationRevision(BaseModel):
    id: UUID
    revision: int = Field(ge=1)

class ExpectationItem(ExpectationInput):
    id: UUID

class ExpectationSet(BaseModel):
    request_id: UUID
    base: list[ExpectationRevision] = Field(max_length=5)
    items: list[ExpectationItem] = Field(max_length=5)
    @model_validator(mode='after')
    def unique_records(self):
        if len({item.id for item in self.items}) != len(self.items) or len({item.id for item in self.base}) != len(self.base):
            raise ValueError('期望记录不可重复')
        return self
