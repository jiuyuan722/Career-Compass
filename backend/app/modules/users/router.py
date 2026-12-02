"""用户模块：维护个人资料、头像、账号及密码。
路由层负责接收参数并接入鉴权与事务依赖，业务处理交给 service。"""
from fastapi import APIRouter, Depends, Response

from app.modules.users.schemas import PasswordChange, PersonalInfoChange, ProfileChange


def install(app, context):
    router = APIRouter()
    service = context.services.users
    db = context.dependencies.db
    current_user = context.dependencies.current_user
    @router.patch('/api/v1/auth/personal-info')
    def update_personal_info(payload: PersonalInfoChange, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.update_personal_info(payload=payload, user=user, session=session)

    @router.patch('/api/v1/auth/profile')
    def update_profile(payload: ProfileChange, response: Response, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.update_profile(payload=payload, response=response, user=user, session=session)

    @router.post('/api/v1/auth/password')
    def change_password(payload: PasswordChange, response: Response, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        # The authenticated session is required; reset-password invalidates all older sessions.
        return service.change_password(payload=payload, response=response, user=user, session=session)

    app.include_router(router)
