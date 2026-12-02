"""Internal account maintenance, atomic job batches and searchable audit history."""
import secrets
from uuid import UUID

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select

from app.modules.administration.audit import audit
from app.modules.administration.models import AdminAudit
from app.modules.auth.models import LoginSession
from app.modules.jobs.models import SharedJob
from app.modules.users.models import User


class AccountStatus(BaseModel):
    enabled: bool


class JobSelection(BaseModel):
    id: UUID
    revision: int = Field(ge=1)


class JobBatch(BaseModel):
    items: list[JobSelection] = Field(min_length=1, max_length=100)
    status: str


def account_data(user):
    return {'id': user.id, 'username': user.email, 'name': user.name, 'enabled': user.enabled,
            'created_at': user.created_at, 'last_login_at': user.last_login_at}


def install(app, admin, db, hash_password, edit_job, job_schema):
    @app.get('/api/v1/admin/users')
    def users(keyword: str = Query('', max_length=120), enabled: bool | None = None,
              page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
              user=Depends(admin, scope='function'), session=Depends(db, scope='function')):
        query = select(User).where(User.is_admin.is_(False))
        if keyword.strip():
            query = query.where(or_(User.email.contains(keyword.strip(), autoescape=True), User.name.contains(keyword.strip(), autoescape=True)))
        if enabled is not None:
            query = query.where(User.enabled == enabled)
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        rows = session.scalars(query.order_by(User.created_at.desc(), User.id).offset((page - 1) * page_size).limit(page_size))
        return {'items': [account_data(row) for row in rows], 'total': total}

    def student(session, rid):
        row = session.scalar(select(User).where(User.id == str(rid)).with_for_update())
        if not row or row.is_admin:
            raise HTTPException(404, '学生账号不存在')
        return row

    @app.patch('/api/v1/admin/users/{rid}/status')
    def status(rid: UUID, payload: AccountStatus, user=Depends(admin, scope='function'), session=Depends(db, scope='function')):
        row = student(session, rid)
        before = account_data(row)
        row.enabled = payload.enabled
        if not payload.enabled:
            session.execute(delete(LoginSession).where(LoginSession.owner_id == row.id))
        audit(session, user, 'user.enable' if payload.enabled else 'user.disable', row.id, before, account_data(row))
        return account_data(row)

    @app.post('/api/v1/admin/users/{rid}/reset-password')
    def reset(rid: UUID, user=Depends(admin, scope='function'), session=Depends(db, scope='function')):
        row = student(session, rid)
        password = secrets.token_urlsafe(18)
        row.password_hash = hash_password(password)
        row.must_change_password = True
        session.execute(delete(LoginSession).where(LoginSession.owner_id == row.id))
        audit(session, user, 'user.reset_password', row.id, after={'username': row.email, 'must_change_password': True})
        return {'temporary_password': password}

    @app.get('/api/v1/admin/audits')
    def audits(keyword: str = Query('', max_length=120), action: str = Query('', max_length=80),
               page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
               user=Depends(admin, scope='function'), session=Depends(db, scope='function')):
        query = select(AdminAudit)
        if keyword.strip():
            query = query.where(or_(AdminAudit.actor_name.contains(keyword.strip(), autoescape=True), AdminAudit.target_id.contains(keyword.strip(), autoescape=True)))
        if action:
            query = query.where(AdminAudit.action == action)
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        rows = session.scalars(query.order_by(AdminAudit.created_at.desc(), AdminAudit.id).offset((page - 1) * page_size).limit(page_size))
        return {'items': [{'id': row.id, 'actor': row.actor_name, 'created_at': row.created_at,
                           'action': row.action, 'target_id': row.target_id, **row.payload} for row in rows], 'total': total}

    @app.post('/api/v1/admin/job-batches')
    def batch(payload: JobBatch, user=Depends(admin, scope='function'), session=Depends(db, scope='function')):
        if payload.status not in {'published', 'needs_review', 'inactive'} or len({item.id for item in payload.items}) != len(payload.items):
            raise HTTPException(422, '岗位状态或选择无效')
        result = []
        for item in payload.items:
            row = session.get(SharedJob, str(item.id))
            if not row:
                raise HTTPException(404, '所选岗位不存在')
            data = {key: value for key, value in row.payload.items() if key in job_schema.model_fields}
            data.update(status=payload.status, revision=item.revision)
            result.append(edit_job(item.id, job_schema(**data), user, session))
        return result
