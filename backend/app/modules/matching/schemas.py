"""匹配模块：协调检索、证据核验、规则计分和结果复用。
接口数据结构在此定义，Pydantic 负责输入格式与字段约束校验。"""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.jobs.schemas import JobFilters


class MatchInput(BaseModel):
    resume_version_id: UUID
    job_id: UUID
    mode: Literal['rules', 'model'] = 'rules'

class RecommendationInput(JobFilters):
    resume_version_id: UUID

class TailorInput(BaseModel):
    resume_version_id: UUID
    job_id: UUID
    items: list[dict] = Field(default_factory=list, max_length=60)
