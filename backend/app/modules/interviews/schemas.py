"""面试模块：协调规划、提问、回答、评分、语音和复盘。
接口数据结构在此定义，Pydantic 负责输入格式与字段约束校验。"""
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.matching.schemas import MatchInput


class InterviewStart(MatchInput):
    target_minutes: int = Field(default=40, ge=5, le=90)
    interaction: Literal['text', 'voice'] = 'text'
    voice_consent: bool = False
    @model_validator(mode='after')
    def voice_requires_consent(self):
        if self.interaction == 'voice' and (not self.voice_consent or self.mode != 'model'):
            raise ValueError('语音面试需同意音频处理并使用真实 AI 模型')
        return self

class Answer(BaseModel):
    answer: str = Field(min_length=1, max_length=10000)
    question_index: int = Field(ge=0)
    active_seconds: float = Field(default=0, ge=0, le=3600)

class InterviewFinish(BaseModel):
    question_index: int = Field(ge=0)
    active_seconds: float = Field(default=0, ge=0, le=3600)

class InterviewExtend(InterviewFinish):
    minutes: int = Field(default=10, ge=5, le=30)
