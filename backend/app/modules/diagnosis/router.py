"""诊断模块：基于简历快照生成诊断和能力画像。
路由层负责接收参数并接入鉴权与事务依赖，业务处理交给 service。"""
from uuid import UUID

from fastapi import APIRouter, Depends

from app.modules.diagnosis import career_profile as career_profile
from app.modules.diagnosis.schemas import ResumeDiagnosisInput


def install(app, context):
    router = APIRouter()
    service = context.services.diagnosis
    db = context.dependencies.db
    current_user = context.dependencies.current_user
    @router.post('/api/v1/resume-versions/{version_id}/career-profile', response_model=career_profile.SavedCareerProfile)
    def generate_career_profile(version_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.generate_career_profile(version_id=version_id, user=user, session=session)

    @router.post('/api/v1/resume-diagnoses', status_code=201)
    def create_resume_diagnosis(payload: ResumeDiagnosisInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.create_resume_diagnosis(payload=payload, user=user, session=session)

    @router.get('/api/v1/resume-diagnoses')
    def list_resume_diagnoses(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.list_resume_diagnoses(user=user, session=session)

    @router.get('/api/v1/resume-diagnoses/{diagnosis_id}')
    def get_resume_diagnosis(diagnosis_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.get_resume_diagnosis(diagnosis_id=diagnosis_id, user=user, session=session)

    @router.delete('/api/v1/resume-diagnoses/{diagnosis_id}', status_code=204)
    def delete_resume_diagnosis(diagnosis_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.delete_resume_diagnosis(diagnosis_id=diagnosis_id, user=user, session=session)

    app.include_router(router)
