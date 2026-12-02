"""简历模块：处理上传、结构化、原位编辑和版本保存。
路由层负责接收参数并接入鉴权与事务依赖，业务处理交给 service。"""
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from app.modules.resumes import structuring as smart_resume
from app.modules.resumes.schemas import ResumeCompletion, ResumeConfirmation, ResumeText


def install(app, context):
    router = APIRouter()
    service = context.services.resumes
    db = context.dependencies.db
    current_user = context.dependencies.current_user
    @router.get('/api/v1/resumes')
    def list_resumes(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.list_resumes(user=user, session=session)

    @router.post('/api/v1/resumes', status_code=201)
    async def upload_resume(request: Request, file: UploadFile = File(), name: str = Form('新简历'), user=Depends(current_user, scope='function')):
        return await service.upload_resume(request=request, file=file, name=name, user=user)

    @router.post('/api/v1/resumes/text', status_code=201)
    def manual_resume(payload: ResumeText, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.manual_resume(payload=payload, user=user, session=session)

    @router.post('/api/v1/resumes/{resume_id}/reparse', status_code=201)
    def reparse(resume_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.reparse(resume_id=resume_id, user=user, session=session)

    @router.get('/api/v1/resumes/{resume_id}/versions')
    def versions(resume_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.versions(resume_id=resume_id, user=user, session=session)

    @router.post('/api/v1/resume-versions/{version_id}/autofill', response_model=smart_resume.AutofillResult, summary='按原始文字智能提取简历候选，不修改已保存内容')
    def autofill_resume(version_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.autofill_resume(version_id=version_id, user=user, session=session)

    @router.patch('/api/v1/resume-versions/{version_id}', status_code=201)
    def confirm_resume(version_id: UUID, payload: ResumeConfirmation, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.confirm_resume(version_id=version_id, payload=payload, user=user, session=session)

    @router.get('/api/v1/resumes/{resume_id}/file')
    def download(resume_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.download(resume_id=resume_id, user=user, session=session)

    @router.post('/api/v1/resume-versions/{version_id}/complete', status_code=201)
    def complete_resume(version_id: UUID, payload: ResumeCompletion, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.complete_resume(version_id=version_id, payload=payload, user=user, session=session)

    @router.post('/api/v1/resumes/structured', status_code=201)
    def create_structured_resume(payload: ResumeCompletion, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.create_structured_resume(payload=payload, user=user, session=session)

    @router.delete('/api/v1/resumes/{resume_id}', status_code=204)
    def delete_resume(resume_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.delete_resume(resume_id=resume_id, user=user, session=session)

    app.include_router(router)
