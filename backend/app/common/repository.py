"""Owner-scoped persistence and resource deletion ordering."""
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.common.identifiers import identifier
from app.common.models import Resource
from app.core.database import now
from app.modules.interviews.models import VoiceSession, VoiceSubmission


class ResourceRepository:
    """公共资源仓储：统一账号隔离、资源写入和关联记录删除顺序。"""
    def resource(self, session, owner, rid, kind):
        """按资源标识、所属账号和资源类型查询；不属于当前账号时统一返回 404。"""
        result = session.scalar(select(Resource).where(Resource.id == str(rid), Resource.owner_id == owner.id, Resource.kind == kind))
        if result is None:
            raise HTTPException(404, '记录不存在')
        return result

    def collection(self, session, owner, kind, parent=None):
        """读取当前账号指定类型的资源，可按父资源筛选，并按创建时间倒序返回。"""
        query = select(Resource).where(Resource.owner_id == owner.id, Resource.kind == kind)
        if parent is not None:
            query = query.where(Resource.parent_id == parent)
        return list(session.scalars(query.order_by(Resource.created_at.desc(), Resource.id)))

    def put(self, session, user, kind, payload, parent=None):
        """生成资源标识并写入当前事务，flush 后返回 ORM 实体，不在此提交事务。"""
        payload = {'id': identifier(), 'created_at': now(), **payload}
        record = Resource(id=payload['id'], owner_id=user.id, kind=kind, parent_id=parent, payload=payload)
        session.add(record)
        session.flush()
        return record

    def remove_related(self, session, user, records, ids):
        """清理简历或岗位关联记录，先删除语音提交及会话，再删除其引用的资源。"""
        related = [record for record in records if record.kind != 'material' and (
            record.id in ids or record.parent_id in ids
            or record.payload.get('resume_version_id') in ids
            or record.payload.get('job_id') in ids
        )]
        interview_ids = [record.id for record in related if record.kind == 'interview']
        # Voice rows reference the interview resource and must be removed before it.
        # Run these statements before marking resources deleted to avoid autoflush.
        if interview_ids:
            session.execute(delete(VoiceSubmission).where(VoiceSubmission.interview_id.in_(interview_ids)))
            session.execute(delete(VoiceSession).where(VoiceSession.interview_id.in_(interview_ids)))
        for record in related:
            session.delete(record)
