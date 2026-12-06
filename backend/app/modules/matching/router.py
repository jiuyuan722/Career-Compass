"""匹配模块：协调检索、证据核验、规则计分和结果复用。
路由层负责接收参数并接入鉴权与事务依赖，业务处理交给 service。"""
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.modules.matching.schemas import MatchInput, RecommendationInput, TailorInput


def install(app, context):
    router = APIRouter()
    service = context.services.matching
    db = context.dependencies.db
    current_user = context.dependencies.current_user
    @router.post('/api/v1/recommendations', status_code=201)
    def recommend(payload: RecommendationInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.recommend(payload=payload, user=user, session=session)

    @router.post('/api/v1/job-matching/recommendations', status_code=201)
    def matching_recommendations(payload: RecommendationInput, request: Request, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.matching_recommendations(payload=payload, request=request, user=user, session=session)

    @router.get('/api/v1/job-matching/{result_id}/jobs/{job_id}')
    def matching_detail(result_id: UUID, job_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.matching_detail(result_id=result_id, job_id=job_id, user=user, session=session)

    @router.post('/api/v1/job-matching/targets', status_code=201)
    def matching_target(payload: MatchInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.matching_target(payload=payload, user=user, session=session)

    @router.post('/api/v1/job-matching/tailor')
    def tailor_resume(payload: TailorInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.tailor_resume(payload=payload, user=user, session=session)

    @router.get('/api/v1/recommendations')
    def recommendations(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.recommendations(user=user, session=session)

    @router.get('/api/v1/recommendations/{recommendation_id}')
    def recommendation(recommendation_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.recommendation(recommendation_id=recommendation_id, user=user, session=session)

    @router.post('/api/v1/matches', status_code=201)
    def match(payload: MatchInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.match(payload=payload, user=user, session=session)

    @router.get('/api/v1/reports')
    def reports(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.reports(user=user, session=session)

    @router.get('/api/v1/matches/{report_id}')
    def report(report_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.report(report_id=report_id, user=user, session=session)

    @router.post('/api/v1/diagnoses')
    def diagnose(report_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.diagnose(report_id=report_id, user=user, session=session)

    @router.get('/api/v1/reports/{report_id}/export')
    def export_report(report_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.export_report(report_id=report_id, user=user, session=session)

    app.include_router(router)
