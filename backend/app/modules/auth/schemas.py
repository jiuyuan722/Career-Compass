"""认证模块：处理注册、登录、Cookie 会话和账号注销。
接口数据结构在此定义，Pydantic 负责输入格式与字段约束校验。"""
import re
from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, field_validator


class Account(BaseModel):
    username: str = Field(min_length=3, max_length=254, validation_alias=AliasChoices('username', 'email'))
    password: str = Field(min_length=10, max_length=128)
    name: str = Field(default='同学', min_length=1, max_length=80)
    role: Literal['student', 'admin'] | None = None
    @field_validator('username')
    @classmethod
    def account_format(cls, v):
        v = v.strip().lower()
        if len(v) < 3 or not re.fullmatch(r'[\w.@+-]+', v):
            raise ValueError('账号至少 3 位，可使用中文、字母、数字及 _ . @ + -，不能含空格')
        return v
    @field_validator('name')
    @classmethod
    def nonblank_name(cls, v):
        if not v.strip():
            raise ValueError('姓名不能为空')
        return v.strip()
