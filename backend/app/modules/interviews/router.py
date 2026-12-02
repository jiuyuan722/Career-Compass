"""面试模块：协调规划、提问、回答、评分、语音和复盘。
路由层负责接收参数并接入鉴权与事务依赖，业务处理交给 service。"""
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.modules.interviews import question_bank as interview_questions
from app.modules.interviews import voice as voice_interview
from app.modules.interviews.schemas import (
    Answer,
    InterviewExtend,
    InterviewFinish,
    InterviewStart,
)


def install(app, context):
    router = APIRouter()
    service = context.services.interviews
    db = context.dependencies.db
    current_user = context.dependencies.current_user
    require_admin = context.dependencies.require_admin
    @router.post('/api/v1/speech/preflight/tts')
    async def speech_preflight_tts(user=Depends(current_user, scope='function')):
        return await service.speech_preflight_tts(user=user)

    @router.post('/api/v1/speech/preflight/asr')
    async def speech_preflight_asr(request: Request, user=Depends(current_user, scope='function')):
        return await service.speech_preflight_asr(request=request, user=user)

    @router.post('/api/v1/interviews', status_code=201)
    def start_interview(payload: InterviewStart, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.start_interview(payload=payload, user=user, session=session)

    @router.get('/api/v1/interviews')
    def list_interviews(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.list_interviews(user=user, session=session)

    @router.get('/api/v1/interviews/{interview_id}')
    def interview(interview_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.interview(interview_id=interview_id, user=user, session=session)

    @router.get('/api/v1/interviews/{interview_id}/review')
    def review_interview(interview_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.review_interview(interview_id=interview_id, user=user, session=session)

    @router.delete('/api/v1/interviews/{interview_id}', status_code=204)
    def delete_interview(interview_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.delete_interview(interview_id=interview_id, user=user, session=session)

    @router.post('/api/v1/interviews/{interview_id}/answers')
    def submit(interview_id: UUID, payload: Answer, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.submit(interview_id=interview_id, payload=payload, user=user, session=session)

    @router.post('/api/v1/interviews/{interview_id}/finish')
    def finish_interview(interview_id: UUID, payload: InterviewFinish, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.finish_interview(interview_id=interview_id, payload=payload, user=user, session=session)

    @router.post('/api/v1/interviews/{interview_id}/extend')
    def extend_interview(interview_id: UUID, payload: InterviewExtend, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.extend_interview(interview_id=interview_id, payload=payload, user=user, session=session)

    @router.get('/api/v1/interviews/{interview_id}/export')
    def export_interview(interview_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.export_interview(interview_id=interview_id, user=user, session=session)

    @router.post('/api/v1/interviews/{interview_id}/retry')
    def retry_interview(interview_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.retry_interview(interview_id=interview_id, user=user, session=session)

    app.include_router(router)
    interview_questions.install(app, require_admin, db)
    voice_interview.install(app, current_user, db)
