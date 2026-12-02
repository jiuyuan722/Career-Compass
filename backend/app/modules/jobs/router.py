"""岗位模块：管理岗位浏览、个人目标、求职期望及摘要。
路由层负责接收参数并接入鉴权与事务依赖，业务处理交给 service。"""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.modules.jobs.schemas import (
    ExpectationInput,
    ExpectationSet,
    JobFilters,
    JobInput,
)


def install(app, context):
    router = APIRouter()
    service = context.services.jobs
    db = context.dependencies.db
    current_user = context.dependencies.current_user
    @router.get('/api/v1/jobs')
    def list_jobs(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.list_jobs(user=user, session=session)

    @router.post('/api/v1/jobs', status_code=201)
    def add_job(payload: JobInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.add_job(payload=payload, user=user, session=session)

    @router.patch('/api/v1/jobs/{job_id}')
    def edit_job(job_id: UUID, payload: JobInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.edit_job(job_id=job_id, payload=payload, user=user, session=session)

    @router.delete('/api/v1/jobs/{job_id}', status_code=204)
    def delete_job(job_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.delete_job(job_id=job_id, user=user, session=session)

    @router.get('/api/v1/job-expectations')
    def expectations(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.expectations(user=user, session=session)

    @router.post('/api/v1/job-expectations', status_code=201)
    def add_expectation(payload: ExpectationInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.add_expectation(payload=payload, user=user, session=session)

    @router.put('/api/v1/job-expectations')
    def save_expectation_set(payload: ExpectationSet, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.save_expectation_set(payload=payload, user=user, session=session)

    @router.patch('/api/v1/job-expectations/{expectation_id}')
    def edit_expectation(expectation_id: UUID, payload: ExpectationInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.edit_expectation(expectation_id=expectation_id, payload=payload, user=user, session=session)

    @router.delete('/api/v1/job-expectations/{expectation_id}', status_code=204)
    def delete_expectation(expectation_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.delete_expectation(expectation_id=expectation_id, user=user, session=session)

    @router.get('/api/v1/public/jobs')
    def public_jobs(keyword: str = Query(default='', max_length=200), page: int = Query(default=1, ge=1), session=Depends(db, scope='function')):
        # Public catalogue never resolves personal expectations or resume data.
        return service.public_jobs(keyword=keyword, page=page, session=session)

    @router.get('/api/v1/shared-jobs')
    def shared_jobs(criteria: Annotated[JobFilters, Query()], user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.shared_jobs(criteria=criteria, user=user, session=session)

    @router.get('/api/v1/shared-jobs/options')
    def shared_job_options(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.shared_job_options(user=user, session=session)

    @router.get('/api/v1/shared-jobs/{job_id}')
    def shared_job(job_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.shared_job(job_id=job_id, user=user, session=session)

    @router.post('/api/v1/shared-jobs/{job_id}/target', status_code=201)
    def source_target(job_id: UUID, response: Response, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.source_target(job_id=job_id, response=response, user=user, session=session)

    app.include_router(router)
