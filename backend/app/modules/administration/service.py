"""管理模块：提供内部用户、题库导入、审计和采集管理。
应用服务负责业务流程；共享依赖由当前应用的 AppContext 注入。"""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.common.context import AppContext

import os
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import func, or_, select, update

from app.common.identifiers import identifier
from app.core.database import now
from app.integrations import documents as documents
from app.modules.administration.audit import audit
from app.modules.administration.schemas import AdminJobInput
from app.modules.jobs.models import JobSyncRun, SharedJob
from app.modules.matching import engine as job_matching
from app.sources import zzu


class Service:
    def __init__(self, context: "AppContext"):
        self.context = context

    def sync_zzu(self, run_id, sessions, limit_per_category):
        try:
            imported = zzu.collect(limit_per_category=limit_per_category)
            with sessions() as session:
                added = updated = 0
                for incoming in imported:
                    stamp = now()
                    incoming['collected_at'] = incoming['collected_at'] or stamp
                    incoming['last_checked_at'] = stamp
                    existing = session.scalar(select(SharedJob).where(SharedJob.source_key == incoming['source_key']))
                    if existing is None:
                        job_id = identifier()
                        session.add(SharedJob(id=job_id, source_key=incoming['source_key'], created_at=stamp, updated_at=stamp, payload=job_matching.prepare_job({**incoming, 'id': job_id, 'revision': 1})))
                        added += 1
                    else:
                        old = existing.payload
                        preserve = {'title': old.get('title'), 'company': old.get('company'), 'location': old.get('location'), 'salary': old.get('salary'), 'description': old.get('description'), 'education': old.get('education'), 'major': old.get('major')}
                        merged = {**old, **incoming, 'id': existing.id, 'last_checked_at': stamp, 'collected_at': old.get('collected_at') or stamp, 'revision': old.get('revision', 1) + 1}
                        if old.get('admin_edited') or incoming['description_quality'] != 'plain':
                            merged.update({key: value for key, value in preserve.items() if value is not None})
                        if old.get('status') == 'published':
                            merged['status'] = 'published'
                        elif old.get('status') == 'inactive':
                            merged['status'] = 'inactive'
                            merged['active'] = False
                        existing.payload = job_matching.prepare_job(merged, old)
                        existing.updated_at = stamp
                        updated += 1
                run = session.get(JobSyncRun, run_id)
                run.status = 'completed'
                run.completed_at = now()
                run.result = {'added': added, 'updated': updated, 'total': len(imported), 'needs_review': sum(1 for x in imported if x['description_quality'] != 'plain')}
                session.commit()
        except Exception as exc:
            with sessions() as session:
                run = session.get(JobSyncRun, run_id)
                if run:
                    run.status = 'failed'
                    run.completed_at = now()
                    run.result = {'error': str(exc)[:500], 'added': 0, 'updated': 0}
                    session.commit()

    def admin_jobs(self, status: Literal['needs_review', 'published', 'inactive'] | None, keyword: str, page: int | None, page_size: int, user, session):
        query = select(SharedJob).where(
            or_(
                SharedJob.payload['database_name'].as_string().is_(None),
                SharedJob.payload['database_name'].as_string() != '综合就业数据库',
            )
        )
        if status:
            query = query.where(SharedJob.payload['status'].as_string() == status)
        if keyword.strip():
            query = query.where(or_(*(SharedJob.payload[key].as_string().contains(keyword.strip(), autoescape=True) for key in ('title', 'company', 'location'))))
        total = session.scalar(select(func.count()).select_from(query.subquery())) if page else 0
        query = query.order_by(SharedJob.updated_at.desc(), SharedJob.id)
        if page:
            query = query.offset((page - 1) * page_size).limit(page_size)
        rows = [{**row.payload, 'id': row.id} for row in session.scalars(query)]
        return {'items': rows, 'total': total} if page else rows

    def admin_create_job(self, payload: AdminJobInput, user, session):
        if payload.status == 'published' and os.getenv('SHARED_JOBS_ENABLED', 'true').lower() != 'true':
            raise HTTPException(409, '学生岗位库尚未启用')
        if payload.status == 'published' and urlsplit(payload.source_url).hostname == 'job.zzu.edu.cn' and os.getenv('ZZU_PUBLICATION_ENABLED', 'true').lower() != 'true':
            raise HTTPException(409, '郑州大学就业网岗位展示尚未获得授权确认')
        if not payload.source_url.startswith('https://'):
            raise HTTPException(422, '岗位来源必须是 HTTPS 链接')
        job_id = identifier()
        stamp = now()
        description = payload.description.strip()
        data = payload.model_dump(exclude={'revision'})
        data['database_name'] = os.getenv('JOB_CATALOGUE_NAME') or '郑州大学就业数据库'
        data.update({'id': job_id, 'source': 'admin', 'source_key': f'admin:{job_id}', 'source_job_id': '', 'published_at': '', 'collected_at': stamp, 'last_checked_at': stamp, 'active': payload.status != 'inactive', 'requirements': documents.requirements(description), 'description_quality': 'plain', 'admin_edited': True, 'revision': 1})
        try:
            data = job_matching.prepare_job(data, supplied=payload.matching_profile)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        row = SharedJob(id=job_id, source_key=data['source_key'], created_at=stamp, updated_at=stamp, payload=data)
        session.add(row)
        audit(session, user, 'job.create', job_id, after=data)
        return data

    def admin_edit_job(self, job_id: UUID, payload: AdminJobInput, user, session):
        row = session.get(SharedJob, str(job_id))
        if row is None:
            raise HTTPException(404, '岗位不存在')
        current = row.payload
        if payload.revision != current.get('revision'):
            raise HTTPException(409, '岗位已更新，请刷新后再编辑')
        if payload.status == 'published' and os.getenv('SHARED_JOBS_ENABLED', 'true').lower() != 'true':
            raise HTTPException(409, '学生岗位库尚未启用')
        if payload.status == 'published' and urlsplit(payload.source_url).hostname == 'job.zzu.edu.cn' and os.getenv('ZZU_PUBLICATION_ENABLED', 'true').lower() != 'true':
            raise HTTPException(409, '郑州大学就业网岗位展示尚未获得授权确认')
        if payload.status == 'published' and current.get('description_quality') in {'obfuscated', 'missing', 'needs_review'} and not current.get('admin_edited') and payload.description.strip() == current.get('description', ''):
            raise HTTPException(409, '请先人工核对并修正 JD，再发布岗位')
        if not payload.source_url.startswith('https://'):
            raise HTTPException(422, '岗位来源必须是 HTTPS 链接')
        data = {**current, **payload.model_dump(exclude={'revision'})}
        description_changed = payload.description.strip() != current.get('description', '')
        data.update({key: current.get(key) for key in ('id', 'source', 'source_key', 'source_job_id', 'published_at', 'collected_at', 'last_checked_at')})
        data.update({'active': payload.status != 'inactive', 'requirements': documents.requirements(payload.description), 'description_quality': 'plain' if description_changed else current.get('description_quality', 'plain'), 'admin_edited': current.get('admin_edited', False) or description_changed, 'revision': current.get('revision', 1) + 1})
        try:
            # The admin form echoes the last saved profile. When JD changes,
            # rebuild that old profile rather than treating it as a new override.
            supplied = payload.matching_profile
            if payload.matching_profile_hash and payload.matching_profile_hash != job_matching.digest(job_matching.job_text(data)):
                supplied = None
            data = job_matching.prepare_job(data, current, supplied)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        if payload.status == 'published':
            data.update({'review_method': 'manual', 'reviewed_at': now(), 'reviewed_by': user.id})
        # Compare-and-swap also protects SQLite, where SELECT FOR UPDATE is ignored.
        changed = session.execute(update(SharedJob).where(SharedJob.id == row.id, SharedJob.updated_at == row.updated_at)
                                  .values(payload=data, updated_at=now()).execution_options(synchronize_session=False))
        if changed.rowcount != 1:
            raise HTTPException(409, '岗位已更新，请刷新后再编辑')
        audit(session, user, 'job.update', row.id, before=current, after=data)
        session.expire(row)
        return data

    def start_zzu_sync(self, background_tasks: BackgroundTasks, limit_per_category: int, user, session):
        if not 1 <= limit_per_category <= 20:
            raise HTTPException(422, '每类岗位采集数量须在 1 到 20 之间')
        active_run = session.scalar(select(JobSyncRun.id).where(JobSyncRun.status.in_(['queued', 'running'])))
        if active_run:
            raise HTTPException(409, '已有同步任务正在进行，请稍后再试')
        run = JobSyncRun(id=identifier(), initiated_by=user.id, status='queued', started_at=now(), completed_at=None, result={})
        session.add(run)
        session.flush()
        background_tasks.add_task(self.sync_zzu, run.id, self.context.sessions, limit_per_category)
        return {'id': run.id, 'status': run.status, 'limit_per_category': limit_per_category}

    def sync_runs(self, user, session):
        return [{'id': run.id, 'status': run.status, 'started_at': run.started_at, 'completed_at': run.completed_at, 'result': run.result} for run in session.scalars(select(JobSyncRun).order_by(JobSyncRun.started_at.desc()).limit(20))]

    def sync_run(self, run_id: UUID, user, session):
        run = session.get(JobSyncRun, str(run_id))
        if run is None:
            raise HTTPException(404, '同步记录不存在')
        return {'id': run.id, 'status': run.status, 'started_at': run.started_at, 'completed_at': run.completed_at, 'result': run.result}
