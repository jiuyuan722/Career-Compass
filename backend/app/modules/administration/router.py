"""管理模块：提供内部用户、题库导入、审计和采集管理。
路由层负责接收参数并接入鉴权与事务依赖，业务处理交给 service。"""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.modules.administration import question_imports as question_imports
from app.modules.administration import workspace as admin_workspace
from app.modules.administration.schemas import AdminJobInput
from app.modules.auth.security import password_hash


def install(app, context):
    router = APIRouter()
    service = context.services.administration
    db = context.dependencies.db
    require_admin = context.dependencies.require_admin
    @router.get('/api/v1/admin/jobs')
    def admin_jobs(status: Literal['needs_review', 'published', 'inactive'] | None = None,
                   keyword: str = Query('', max_length=120), page: int | None = Query(None, ge=1),
                   page_size: int = Query(25, ge=1, le=100), user=Depends(require_admin), session=Depends(db, scope='function')):
        return service.admin_jobs(status=status, keyword=keyword, page=page, page_size=page_size, user=user, session=session)

    @router.post('/api/v1/admin/jobs', status_code=201)
    def admin_create_job(payload: AdminJobInput, user=Depends(require_admin), session=Depends(db, scope='function')):
        return service.admin_create_job(payload=payload, user=user, session=session)

    @router.patch('/api/v1/admin/jobs/{job_id}')
    def admin_edit_job(job_id: UUID, payload: AdminJobInput, user=Depends(require_admin), session=Depends(db, scope='function')):
        return service.admin_edit_job(job_id=job_id, payload=payload, user=user, session=session)

    @router.post('/api/v1/admin/zzu/sync', status_code=202)
    def start_zzu_sync(background_tasks: BackgroundTasks, limit_per_category: int = 5, user=Depends(require_admin), session=Depends(db, scope='function')):
        return service.start_zzu_sync(background_tasks=background_tasks, limit_per_category=limit_per_category, user=user, session=session)

    @router.get('/api/v1/admin/sync-runs')
    def sync_runs(user=Depends(require_admin), session=Depends(db, scope='function')):
        return service.sync_runs(user=user, session=session)

    @router.get('/api/v1/admin/sync-runs/{run_id}')
    def sync_run(run_id: UUID, user=Depends(require_admin), session=Depends(db, scope='function')):
        return service.sync_run(run_id=run_id, user=user, session=session)

    app.include_router(router)
    admin_workspace.install(app, require_admin, db, password_hash, service.admin_edit_job, AdminJobInput)
    question_imports.install(app, require_admin, db)
