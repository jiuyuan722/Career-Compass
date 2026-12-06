"""认证模块：处理注册、登录、Cookie 会话和账号注销。
应用服务负责业务流程；共享依赖由当前应用的 AppContext 注入。"""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.common.context import AppContext

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.common.identifiers import identifier
from app.common.models import Resource
from app.core.database import now
from app.modules.auth.models import LoginSession
from app.modules.auth.schemas import Account
from app.modules.auth.security import password_hash
from app.modules.interviews.models import InterviewMemory, VoiceSession, VoiceSubmission
from app.modules.jobs.models import JobExpectation
from app.modules.matching.models import MatchingArtifact
from app.modules.users.models import User

DUMMY_PASSWORD_HASH = password_hash('dummy-verification-password', '0' * 32)


class Service:
    def __init__(self, context: "AppContext"):
        self.context = context

    def start_session(self, session, user, response):
        user.last_login_at = now()
        token = secrets.token_urlsafe(32)
        session.add(LoginSession(token_hash=hashlib.sha256(token.encode()).hexdigest(), owner_id=user.id, expires_at=(datetime.now(timezone.utc) + timedelta(days=7)).isoformat()))
        response.set_cookie('career_session', token, httponly=True, samesite='strict', secure=os.getenv('COOKIE_SECURE', 'false').lower() == 'true', max_age=604800, path='/')
        return {'id': user.id, 'name': user.name, 'email': user.email}

    def public_user(self, user):
        return {'id': user.id, 'name': user.name, 'username': user.email, 'email': user.email, 'is_admin': user.is_admin,
                'must_change_password': user.must_change_password, 'avatar': user.avatar, 'personal_info': user.personal_info or {}}

    def register(self, payload: Account, response: Response, session):
        if payload.role == 'admin':
            raise HTTPException(403, '管理员账号由本地运维创建，不开放注册')
        user = User(id=identifier(), email=payload.username, name=payload.name, password_hash=password_hash(payload.password))
        session.add(user)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, '该账号已注册')
        self.start_session(session, user, response)
        return self.public_user(user)

    def login(self, payload: Account, response: Response, session):
        user = session.scalar(select(User).where(User.email == payload.username))
        stored = user.password_hash if user else DUMMY_PASSWORD_HASH
        if not hmac.compare_digest(password_hash(payload.password, stored.split(':')[0]), stored) or not user:
            raise HTTPException(401, '账号或密码不正确')
        if payload.role is not None and (payload.role == 'admin') != user.is_admin:
            raise HTTPException(403, '账号身份与登录入口不符，请切换用户或管理员登录')
        if not user.enabled:
            raise HTTPException(403, '账号已停用，请联系管理员')
        self.start_session(session, user, response)
        return self.public_user(user)

    def me(self, user):
        return self.public_user(user)

    def logout(self, request: Request, response: Response, session):
        token = request.cookies.get('career_session', '')
        session.execute(delete(LoginSession).where(LoginSession.token_hash == hashlib.sha256(token.encode()).hexdigest()))
        response.delete_cookie('career_session', path='/')

    def delete_account(self, user, session, response: Response | None = None):
        if user.is_admin:
            raise HTTPException(403, '管理员账号不支持自助注销')
        file_keys = [
            r.payload['file_key']
            for r in self.context.resources.collection(session, user, 'resume') + self.context.resources.collection(session, user, 'material')
            if r.payload.get('file_key')
        ]
        session.execute(delete(VoiceSubmission).where(VoiceSubmission.interview_id.in_(select(VoiceSession.interview_id).where(VoiceSession.owner_id == user.id))))
        session.execute(delete(VoiceSession).where(VoiceSession.owner_id == user.id))
        session.execute(delete(InterviewMemory).where(InterviewMemory.owner_id == user.id))
        session.execute(delete(JobExpectation).where(JobExpectation.owner_id == user.id))
        session.execute(delete(Resource).where(Resource.owner_id == user.id))
        session.execute(delete(LoginSession).where(LoginSession.owner_id == user.id))
        session.execute(delete(MatchingArtifact).where(MatchingArtifact.owner_id == user.id))
        session.delete(user)
        session.commit()
        for key in file_keys:
            try:
                self.context.storage.delete(key)
            except Exception:
                pass
        if response is not None:
            response.delete_cookie('career_session', path='/')
