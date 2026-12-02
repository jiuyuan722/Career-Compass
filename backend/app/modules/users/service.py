"""用户模块：维护个人资料、头像、账号及密码。
应用服务负责业务流程；共享依赖由当前应用的 AppContext 注入。"""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.common.context import AppContext

import hmac

from fastapi import HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.modules.auth.models import LoginSession
from app.modules.auth.security import password_hash
from app.modules.users.models import User
from app.modules.users.schemas import PasswordChange, PersonalInfoChange, ProfileChange


class Service:
    def __init__(self, context: "AppContext"):
        self.context = context

    def update_personal_info(self, payload: PersonalInfoChange, user, session):
        user.name = payload.name
        user.personal_info = payload.model_dump(exclude={'name'})
        return self.context.services.auth.public_user(user)

    def update_profile(self, payload: ProfileChange, response: Response, user, session):
        if payload.username != user.email:
            if not hmac.compare_digest(password_hash(payload.current_password, user.password_hash.split(':')[0]), user.password_hash):
                raise HTTPException(403, '当前密码不正确')
            if session.scalar(select(User.id).where(User.email == payload.username, User.id != user.id)):
                raise HTTPException(409, '该账号已被使用')
            user.email = payload.username
            session.execute(delete(LoginSession).where(LoginSession.owner_id == user.id))
            self.context.services.auth.start_session(session, user, response)
        user.name = payload.name
        if 'avatar' in payload.model_fields_set:
            user.avatar = payload.avatar
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, '该账号已被使用') from None
        return self.context.services.auth.public_user(user)

    def change_password(self, payload: PasswordChange, response: Response, user, session):
        if not user.must_change_password and not hmac.compare_digest(password_hash(payload.current_password, user.password_hash.split(':')[0]), user.password_hash):
            raise HTTPException(403, '当前密码不正确')
        if hmac.compare_digest(password_hash(payload.password, user.password_hash.split(':')[0]), user.password_hash):
            raise HTTPException(422, '新密码不能与临时密码相同')
        user.password_hash = password_hash(payload.password)
        user.must_change_password = False
        session.execute(delete(LoginSession).where(LoginSession.owner_id == user.id))
        self.context.services.auth.start_session(session, user, response)
        return self.context.services.auth.public_user(user)
