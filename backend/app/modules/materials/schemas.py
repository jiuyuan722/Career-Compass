"""材料模块：识别材料字段、生成核对项并与简历比较。
接口数据结构在此定义，Pydantic 负责输入格式与字段约束校验。"""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.resumes.schemas import ResumeText

MaterialCategory = Literal['education', 'certificate', 'internship', 'agreement', 'other']

class MaterialText(ResumeText):
    category: MaterialCategory = 'other'
    revision: int = Field(ge=1)
    resume_version_id: UUID | None = None

class MaterialResumeComparison(BaseModel):
    resume_version_id: UUID
    text: str | None = Field(default=None, max_length=40000)
    category: MaterialCategory | None = None

class MaterialAutofill(BaseModel):
    revision: int = Field(ge=1)
