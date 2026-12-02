"""认证模块：处理注册、登录、Cookie 会话和账号注销。
路由层负责接收参数并接入鉴权与事务依赖，业务处理交给 service。"""
from fastapi import APIRouter, Depends, Request, Response

from app.modules.auth.schemas import Account


def install(app, context):
    router = APIRouter()
    service = context.services.auth
    db = context.dependencies.db
    current_user = context.dependencies.current_user
    @router.post('/api/v1/auth/register', status_code=201)
    def register(payload: Account, response: Response, session=Depends(db, scope='function')):
        return service.register(payload=payload, response=response, session=session)

    @router.post('/api/v1/auth/login')
    def login(payload: Account, response: Response, session=Depends(db, scope='function')):
        return service.login(payload=payload, response=response, session=session)

    @router.get('/api/v1/auth/me')
    def me(user=Depends(current_user, scope='function')):
        return service.me(user=user)

    @router.post('/api/v1/auth/logout', status_code=204)
    def logout(request: Request, response: Response, session=Depends(db, scope='function')):
        return service.logout(request=request, response=response, session=session)

    @router.delete('/api/v1/auth/account', status_code=204)
    def delete_account(response: Response, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.delete_account(user=user, session=session, response=response)

    app.include_router(router)
