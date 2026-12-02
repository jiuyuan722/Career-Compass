"""诊断模块：基于简历快照生成诊断和能力画像。
接口数据结构在此定义，Pydantic 负责输入格式与字段约束校验。"""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class ResumeDiagnosisInput(BaseModel):
    resume_version_id: UUID
    mode: Literal['rules', 'model'] = 'model'
