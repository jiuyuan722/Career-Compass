"""岗位模块：管理岗位浏览、个人目标、求职期望及摘要。
应用服务负责业务流程；共享依赖由当前应用的 AppContext 注入。"""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.common.context import AppContext

import os
from collections import Counter
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException, Query, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.common.identifiers import identifier
from app.common.models import Resource
from app.core.database import now
from app.integrations import documents as documents
from app.modules.jobs import filters as job_filters
from app.modules.jobs import roles as job_roles
from app.modules.jobs.models import JobExpectation, SharedJob
from app.modules.jobs.schemas import (
    ExpectationInput,
    ExpectationSet,
    JobFilters,
    JobInput,
)
from app.modules.matching import engine as job_matching
from app.modules.users.models import User


class Service:
    def __init__(self, context: "AppContext"):
        self.context = context

    def catalogue_visible(self, job):
        """同时检查发布、有效状态、当前岗位库及来源开关，确定岗位是否可参与浏览和推荐。"""
        if job.get('database_name') == '综合就业数据库':
            return False
        return (job.get('status') == 'published' and job.get('active') and
                (not os.getenv('JOB_CATALOGUE_NAME') or job.get('database_name') == os.getenv('JOB_CATALOGUE_NAME')) and
                (urlsplit(job.get('source_url', '')).hostname != 'job.zzu.edu.cn' or
                 os.getenv('ZZU_PUBLICATION_ENABLED', 'true').lower() == 'true'))

    def expectation_row(self, session, user, expectation_id):
        row = session.get(JobExpectation, str(expectation_id))
        if row is None or row.owner_id != user.id:
            raise HTTPException(404, '求职期望不存在')
        return row

    def expectation_data(self, row):
        return {'id': row.id, 'filters': row.filters, 'revision': row.revision, 'created_at': row.created_at, 'updated_at': row.updated_at}

    def lock_expectations(self, session, user):
        """对账号执行无值变更的更新以串行化期望集合修改，兼容空集合与 SQLite/PostgreSQL。"""
        session.execute(update(User).where(User.id == user.id).values(name=User.name))

    def resolved_filters(self, session, user, payload):
        """解析单组期望，保留搜索关键词；禁止把期望与额外直接筛选条件混用。"""
        filters = JobFilters.model_validate(payload.model_dump())
        if filters.expectation_id:
            row = self.expectation_row(session, user, filters.expectation_id)
            direct = filters.model_dump(exclude={'expectation_id', 'keyword'})
            if direct != JobFilters().model_dump(exclude={'expectation_id', 'keyword'}):
                raise HTTPException(422, '使用求职期望时，请勿同时传入其他筛选条件')
            filters = JobFilters.model_validate({**row.filters, 'expectation_id': row.id, 'keyword': filters.keyword})
        return filters

    def filter_groups(self, session, user, payload):
        """解析多组期望及快照，供候选筛选和匹配缓存键共同使用。"""
        if not payload.expectation_ids:
            return [self.resolved_filters(session, user, payload)], []
        direct = payload.model_dump(exclude={'expectation_id', 'expectation_ids', 'keyword', 'resume_version_id'})
        if direct != JobFilters().model_dump(exclude={'expectation_id', 'expectation_ids', 'keyword'}):
            raise HTTPException(422, '使用求职期望时，请勿同时传入其他筛选条件')
        rows = [self.expectation_row(session, user, value) for value in dict.fromkeys(payload.expectation_ids)]
        return [JobFilters.model_validate({**row.filters, 'keyword': payload.keyword}) for row in rows], [self.expectation_data(row) for row in rows]

    def job_payload(self, payload, revision):
        data = payload.model_dump(exclude={'revision', 'confirmed'})
        reqs = data['requirements'] if data['requirements'] is not None else documents.requirements(payload.description)
        if not payload.title.strip() or not payload.description.strip() or not reqs:
            raise HTTPException(422, '岗位名称、描述和至少一项要求不能为空')
        for req in reqs:
            if not req['label'].strip() or not req['source'].strip() or req['source'] not in payload.description:
                raise HTTPException(422, '每项要求必须引用 JD 中的连续原文')
        return job_matching.prepare_job({**data, 'requirements': reqs, 'revision': revision, 'status': 'confirmed' if payload.confirmed else 'needs_confirmation'})

    def list_jobs(self, user, session):
        return [j.payload for j in self.context.resources.collection(session, user, 'job')]

    def add_job(self, payload: JobInput, user, session):
        return self.context.resources.put(session, user, 'job', self.job_payload(payload, 1)).payload

    def edit_job(self, job_id: UUID, payload: JobInput, user, session):
        record = self.context.resources.resource(session, user, job_id, 'job')
        if payload.revision != record.payload['revision']:
            raise HTTPException(409, '岗位已更新，请刷新后再保存')
        if record.payload.get('description_warning') and payload.description == record.payload['description'] and payload.confirmed:
            raise HTTPException(409, '来源 JD 尚未核实，请补全或修正岗位描述后再确认')
        warning = record.payload.get('description_warning', '') if payload.description == record.payload['description'] else ''
        previous = record.payload
        data = {**previous, **self.job_payload(payload, previous['revision'] + 1), 'description_warning': warning}
        record.payload = job_matching.prepare_job(data, previous)
        return record.payload

    def delete_job(self, job_id: UUID, user, session):
        record = self.context.resources.resource(session, user, job_id, 'job')
        self.context.resources.remove_related(session, user, list(session.scalars(select(Resource).where(Resource.owner_id == user.id))), {record.id})

    def expectations(self, user, session):
        rows = session.scalars(select(JobExpectation).where(JobExpectation.owner_id == user.id).order_by(JobExpectation.created_at, JobExpectation.id))
        return [self.expectation_data(row) for row in rows]

    def add_expectation(self, payload: ExpectationInput, user, session):
        self.lock_expectations(session, user)
        for slot in range(1, 6):
            row = JobExpectation(id=identifier(), owner_id=user.id, slot=slot, filters=payload.filters.model_dump(mode='json'))
            try:
                with session.begin_nested():
                    session.add(row)
                    session.flush()
                return self.expectation_data(row)
            except IntegrityError:
                continue
        raise HTTPException(409, '最多保存五个求职期望，请先删除已有期望')

    def save_expectation_set(self, payload: ExpectationSet, user, session):
        self.lock_expectations(session, user)
        key = str(payload.request_id)
        request = payload.model_dump(mode='json')
        previous = session.scalar(select(Resource).where(Resource.owner_id == user.id, Resource.kind == 'expectation_save', Resource.source_key == key))
        if previous:
            if previous.payload['request'] != request:
                raise HTTPException(409, '请勿重复使用不同内容的保存请求')
            return previous.payload['items']
        saved = self.apply_expectation_set(payload, user, session)
        receipt = self.context.resources.put(session, user, 'expectation_save', {'request': request, 'items': saved})
        receipt.source_key = key
        return saved

    def apply_expectation_set(self, payload, user, session):
        """在当前事务中按集合版本更新求职期望，校验请求幂等性和并发修改。"""
        rows = list(session.scalars(select(JobExpectation).where(JobExpectation.owner_id == user.id).order_by(JobExpectation.created_at, JobExpectation.id)))
        if {row.id: row.revision for row in rows} != {str(item.id): item.revision for item in payload.base}:
            raise HTTPException(409, '求职期望已更新，草稿已保留，请重新核对后保存')
        existing = {row.id: row for row in rows}
        wanted = {str(item.id) for item in payload.items}
        for item in payload.items:
            if str(item.id) not in existing and session.get(JobExpectation, str(item.id)) is not None:
                raise HTTPException(404, '求职期望不存在')
        for row in rows:
            if row.id not in wanted:
                session.delete(row)
        session.flush()
        slots = {row.slot for row in rows if row.id in wanted}
        for item in payload.items:
            row = existing.get(str(item.id))
            filters = item.filters.model_dump(mode='json')
            if row is not None:
                if row.filters != filters:
                    row.filters = filters
                    row.updated_at = now()
            else:
                slot = next(value for value in range(1, 6) if value not in slots)
                slots.add(slot)
                session.add(JobExpectation(id=str(item.id), owner_id=user.id, slot=slot, filters=filters))
        session.flush()
        saved = [self.expectation_data(row) for row in session.scalars(select(JobExpectation).where(JobExpectation.owner_id == user.id).order_by(JobExpectation.created_at, JobExpectation.id))]
        return saved

    def edit_expectation(self, expectation_id: UUID, payload: ExpectationInput, user, session):
        self.lock_expectations(session, user)
        row = self.expectation_row(session, user, expectation_id)
        if payload.revision != row.revision:
            raise HTTPException(409, '求职期望已更新，请重新打开后修改')
        row.filters = payload.filters.model_dump(mode='json')
        row.updated_at = now()
        session.flush()
        return self.expectation_data(row)

    def delete_expectation(self, expectation_id: UUID, user, session):
        self.lock_expectations(session, user)
        session.delete(self.expectation_row(session, user, expectation_id))

    def public_jobs(self, keyword: str, page: int, session):
        fields = ('title', 'company', 'location', 'salary', 'category', 'description', 'education', 'major', 'industry', 'job_function', 'experience', 'source', 'source_url', 'published_at', 'last_checked_at', 'description_quality', 'card_summary')
        visible = []
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() == 'true':
            for row in session.scalars(select(SharedJob).order_by(SharedJob.updated_at.desc(), SharedJob.id)):
                job = row.payload
                if self.catalogue_visible(job) and (not keyword.strip() or keyword.strip().casefold() in ' '.join(str(job.get(key) or '') for key in ('title', 'company', 'description')).casefold()):
                    visible.append({'id': row.id, **{key: job.get(key) for key in fields}})
        visible.sort(key=job_filters.card_content_priority, reverse=True)
        return {'items': visible[(page - 1) * 12:page * 12], 'total': len(visible), 'page': page}

    def shared_jobs(self, criteria: Annotated[JobFilters, Query()], user, session):
        groups, _ = self.filter_groups(session, user, criteria)
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() != 'true':
            return []
        rows = session.scalars(select(SharedJob).order_by(SharedJob.updated_at.desc()))
        jobs = [{**row.payload, 'id': row.id} for row in rows if self.catalogue_visible(row.payload) and any(job_filters.meets_constraints(row.payload, group) for group in groups)]
        return sorted(jobs, key=job_filters.card_content_priority, reverse=True)

    def shared_job_options(self, user, session):
        counts = {key: Counter() for key in ('locations', 'positions', 'industries', 'job_functions', 'majors')}
        role_counts = Counter()
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() == 'true':
            for row in session.scalars(select(SharedJob)):
                job = row.payload
                if not self.catalogue_visible(job):
                    continue
                role_counts.update(job_roles.role_ids(job))
                counts['locations'].update(job_filters.city_options(job.get('location')))
                counts['majors'].update(job_filters.major_options(job.get('major')))
                for field, source in [('positions', 'title'), ('industries', 'industry'), ('job_functions', 'job_function')]:
                    value = (job.get(source) or '').strip()
                    if value and value not in {'/', '-'} and len(value) <= 200:
                        counts[field][value] += 1
        return {**{field: [{'value': value, 'count': count} for value, count in sorted(counter.items(), key=lambda item: (-item[1], item[0]))] for field, counter in counts.items()}, 'roles': job_roles.catalogue(role_counts)}

    def shared_job(self, job_id: UUID, user, session):
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() != 'true':
            raise HTTPException(404, '岗位不存在')
        row = session.get(SharedJob, str(job_id))
        if row is None or not self.catalogue_visible(row.payload):
            raise HTTPException(404, '岗位不存在')
        return {**row.payload, 'id': row.id}

    def source_target(self, job_id: UUID, response: Response, user, session):
        source = self.shared_job(job_id, user, session)
        source_key = source['source_key']
        query = select(Resource).where(Resource.owner_id == user.id, Resource.kind == 'job', Resource.source_key == source_key)
        existing = session.scalar(query)
        if existing:
            response.status_code = 200
            return existing.payload
        description = source.get('description') or ''
        bad = source.get('description_quality') in {'missing', 'obfuscated', 'needs_review'} or not description.strip()
        stamp, target_id = now(), identifier()
        data = {'id': target_id, 'created_at': stamp, 'title': source['title'], 'company': source.get('company', ''), 'location': source.get('location', ''), 'description': description, 'requirements': [] if bad else documents.requirements(description), 'revision': 1, 'status': 'needs_confirmation', 'source_shared_job_id': str(job_id), 'source_url': source['source_url'], 'source_key': source_key, 'source_snapshot': source, 'description_warning': '来源 JD 尚未完整解析，请补全或修正描述后再确认。' if bad else ''}
        data = job_matching.prepare_job({**source, **data})
        record = Resource(id=target_id, owner_id=user.id, kind='job', source_key=source_key, payload=data)
        try:
            with session.begin_nested():
                session.add(record)
                session.flush()
        except IntegrityError:
            existing = session.scalar(query)
            if existing is None:
                raise
            response.status_code = 200
            return existing.payload
        return record.payload
