"""Database transaction and authentication dependencies."""
import hashlib
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm.exc import StaleDataError

from app.core.database import now
from app.modules.auth.models import LoginSession
from app.modules.users.models import User


def build_dependencies(sessions):
    """为当前应用绑定会话工厂，生成事务、当前用户和管理员鉴权依赖。"""
    def db():
        # 一次请求共享一个事务；异常由会话上下文回滚，版本冲突转换为前端可处理的 409。
        with sessions() as session:
            try:
                yield session
                session.commit()
            except StaleDataError:
                session.rollback()
                raise HTTPException(409, '数据已更新，请刷新后再试')
    def current_user(request: Request, session=Depends(db, scope='function')):
        token = request.cookies.get('career_session', '')
        login = session.get(LoginSession, hashlib.sha256(token.encode()).hexdigest())
        if not login or login.expires_at <= now():
            raise HTTPException(401, '请先登录')
        user = session.get(User, login.owner_id)
        if user is None or not user.enabled:
            raise HTTPException(401, '请先登录')
        if user.must_change_password and request.url.path not in {'/api/v1/auth/me', '/api/v1/auth/logout', '/api/v1/auth/password'}:
            raise HTTPException(403, '请先修改临时密码')
        if user.is_admin and not request.url.path.startswith(('/api/v1/admin/', '/api/v1/auth/', '/api/v1/config')):
            raise HTTPException(403, '管理员账号仅用于后台管理，请使用用户账号访问学生功能')
        return user
    def require_admin(user=Depends(current_user)):
        if not user.is_admin:
            raise HTTPException(403, '此功能仅限内部管理员')
        return user

    return Dependencies(db, current_user, require_admin)

@dataclass(frozen=True)
class Dependencies:
    db: Callable
    current_user: Callable
    require_admin: Callable
