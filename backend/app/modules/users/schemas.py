"""用户模块：维护个人资料、头像、账号及密码。
接口数据结构在此定义，Pydantic 负责输入格式与字段约束校验。"""
import base64
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.auth.schemas import Account


class PasswordChange(BaseModel):
    password: str = Field(min_length=10, max_length=128)
    current_password: str = Field(default='', max_length=128)

class PersonalInfoChange(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    age: int | None = Field(default=None, ge=1, le=120, strict=True)
    gender: Literal['', '男', '女', '不愿透露'] = ''
    university: str = Field(default='', max_length=200)
    education: Literal['', '高中及以下', '中专/中职', '大专', '本科', '硕士', '博士', '其他'] = ''
    @field_validator('name')
    @classmethod
    def valid_name(cls, value):
        return Account.nonblank_name(value)
    @field_validator('university')
    @classmethod
    def trim_university(cls, value):
        return value.strip()

class ProfileChange(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    username: str = Field(min_length=3, max_length=254)
    current_password: str = Field(default='', max_length=128)
    avatar: str | None = Field(default=None, max_length=200000)
    @field_validator('name')
    @classmethod
    def valid_name(cls, value):
        return Account.nonblank_name(value)
    @field_validator('username')
    @classmethod
    def valid_account(cls, value):
        return Account.account_format(value)
    @field_validator('avatar')
    @classmethod
    def valid_avatar(cls, value):
        if not value:
            return None
        try:
            from io import BytesIO

            from PIL import Image
            if not value.startswith('data:image/jpeg;base64,'):
                raise ValueError('头像需为 JPEG 图片')
            raw = base64.b64decode(value.split(',', 1)[1], validate=True)
            with Image.open(BytesIO(raw)) as image:
                if image.format != 'JPEG' or max(image.size) > 512:
                    raise ValueError('头像尺寸过大')
                image.verify()
        except Exception:
            raise ValueError('头像格式无效，请重新选择图片') from None
        return value
