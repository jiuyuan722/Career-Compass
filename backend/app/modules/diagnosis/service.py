"""诊断模块：基于简历快照生成诊断和能力画像。
应用服务负责业务流程；共享依赖由当前应用的 AppContext 注入。"""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.common.context import AppContext

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm.exc import StaleDataError

from app.integrations import llm as llm
from app.modules.diagnosis import career_profile as career_profile
from app.modules.diagnosis import engine as resume_diagnosis
from app.modules.diagnosis.schemas import ResumeDiagnosisInput


class Service:
    def __init__(self, context: "AppContext"):
        self.context = context

    def generate_career_profile(self, version_id: UUID, user, session):
        """为已保存简历生成能力画像；同一版本已有画像时复用，并处理并发更新冲突。"""
        version = self.context.resources.resource(session, user, version_id, 'version')
        if version.payload['status'] != 'confirmed':
            raise HTTPException(409, '请先保存当前简历，再生成 AI 画像。')
        profile = version.payload.get('career_profile')
        if profile is not None:
            return profile
        profile = career_profile.generate(version.payload)
        version.payload = {**version.payload, 'career_profile': profile}
        try:
            session.flush()
        except StaleDataError:
            session.rollback()
            saved = self.context.resources.resource(session, user, version_id, 'version').payload.get('career_profile')
            if saved is None:
                raise HTTPException(409, '简历已更新，请重试。') from None
            return saved
        return profile

    def create_resume_diagnosis(self, payload: ResumeDiagnosisInput, user, session):
        """查找同一版本、模式、文本和分区内容的诊断，命中后直接返回，否则生成快照记录。"""
        version = self.context.resources.resource(session, user, payload.resume_version_id, 'version').payload
        if not version.get('text', '').strip():
            raise HTTPException(409, version.get('parse_error') or '简历没有可读内容，请先补充。')
        for row in self.context.resources.collection(session, user, 'resume_diagnosis', version['resume_id']):
            previous = row.payload
            snapshot = previous.get('resume_snapshot', {})
            if (previous.get('resume_version_id') == version['id']
                    and previous.get('mode') == payload.mode
                    and snapshot.get('text') == version.get('text')
                    and snapshot.get('content') == version.get('content')):
                return previous
        config = llm.resolve() if payload.mode == 'model' else None
        result = resume_diagnosis.diagnose(version, payload.mode, config)
        return self.context.resources.put(session, user, 'resume_diagnosis', {'resume_version_id': version['id'],
            'resume_snapshot': version, 'provider': config.provider if config else 'rules',
            'model': config.model if config else 'basic-v1', 'diagnosis_version': 'resume-diagnosis-v1', **result},
            version['resume_id']).payload

    def list_resume_diagnoses(self, user, session):
        return [row.payload for row in self.context.resources.collection(session, user, 'resume_diagnosis')]

    def get_resume_diagnosis(self, diagnosis_id: UUID, user, session):
        return self.context.resources.resource(session, user, diagnosis_id, 'resume_diagnosis').payload

    def delete_resume_diagnosis(self, diagnosis_id: UUID, user, session):
        session.delete(self.context.resources.resource(session, user, diagnosis_id, 'resume_diagnosis'))
