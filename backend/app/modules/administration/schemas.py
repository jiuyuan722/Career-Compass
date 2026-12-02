"""管理模块：提供内部用户、题库导入、审计和采集管理。
接口数据结构在此定义，Pydantic 负责输入格式与字段约束校验。"""
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.matching import engine as job_matching


class AdminJobInput(BaseModel):
    matching_profile: job_matching.Profile | None = None
    matching_profile_hash: str | None = None
    title: str = Field(min_length=1, max_length=120)
    company: str = Field(default='', max_length=120)
    location: str = Field(default='', max_length=120)
    salary: str = Field(default='', max_length=120)
    category: Literal['full_time', 'internship', 'part_time', 'unspecified', 'unknown']
    description: str = Field(min_length=1, max_length=20000)
    education: str = Field(default='', max_length=300)
    major: str = Field(default='', max_length=500)
    industry: str = Field(default='', max_length=200)
    job_function: str = Field(default='', max_length=200)
    experience: str = Field(default='', max_length=200)
    source_url: str = Field(min_length=1, max_length=1000)
    status: Literal['needs_review', 'published', 'inactive'] = 'needs_review'
    revision: int | None = None
