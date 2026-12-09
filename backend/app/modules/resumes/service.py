"""简历模块：处理上传、结构化、原位编辑和版本保存。
应用服务负责业务流程；共享依赖由当前应用的 AppContext 注入。"""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.common.context import AppContext

import json
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.common.models import Resource
from app.core.database import now
from app.integrations import documents as documents
from app.modules.jobs.models import JobExpectation
from app.modules.matching import engine as job_matching
from app.modules.matching.skills import extract_resume_hard_profile
from app.modules.resumes import structuring as smart_resume
from app.modules.resumes.schemas import ResumeCompletion, ResumeConfirmation, ResumeText
from app.modules.users.models import User


class Service:
    def __init__(self, context: "AppContext"):
        self.context = context

    def resume_data(self, session, user, record):
        return {**record.payload, 'versions': [v.payload for v in self.context.resources.collection(session, user, 'version', record.id)]}

    def list_resumes(self, user, session):
        return [self.resume_data(session, user, r) for r in self.context.resources.collection(session, user, 'resume')]

    def save_uploaded_resume(self, owner_id, name, original_name, raw, suffix, extracted, structured):
        """在独立会话中保存原文件、简历和首个已保存版本；数据库失败时清理已写入文件。"""
        with self.context.sessions() as session:
            owner = session.get(User, owner_id)
            if owner is None:
                raise HTTPException(401, '请先登录')
            record = self.context.resources.put(session, owner, 'resume', {'name': name.strip()[:120] or '新简历'})
            filename = record.id + suffix
            self.context.storage.put(filename, raw)
            record.payload = {**record.payload, 'file_key': filename, 'filename': original_name.replace('\\', '/').split('/')[-1]}
            try:
                self.context.resources.put(session, owner, 'version', {'resume_id': record.id, 'name': record.payload['name'], 'number': 1, 'status': 'confirmed', 'auto_saved': True, 'parse_error': None, 'extraction_pages': extracted['pages'], **structured}, record.id)
                result = self.resume_data(session, owner, record)
                session.commit()
            except Exception:
                self.context.storage.delete(filename)
                raise
            return result

    async def uploaded_resume_events(self, owner_id, name, original_name, raw, suffix):
        """依次执行文本提取、结构化和持久化，按完成阶段输出上传进度。
        提取失败或文本为空时直接报错，不创建失败简历记录。"""
        yield {'progress': 25}
        extracted = await run_in_threadpool(documents.extract_detail, raw, suffix)
        text, error = extracted['text'], extracted['error']
        if error or not text.strip():
            raise HTTPException(422, error or '未提取到文字，请上传清晰文件或手动录入。')
        yield {'progress': 50}
        structured = await run_in_threadpool(smart_resume.structure, text)
        yield {'progress': 75}
        resume = await run_in_threadpool(self.save_uploaded_resume, owner_id, name, original_name, raw, suffix, extracted, structured)
        yield {'progress': 100, 'resume': resume}

    async def stream_resume_upload(self, events):
        """将进度事件编码为 NDJSON；流已建立后的业务错误通过 detail 事件返回。"""
        try:
            async for event in events:
                yield json.dumps(event, ensure_ascii=False) + '\n'
        except HTTPException as error:
            yield json.dumps({'detail': error.detail}, ensure_ascii=False) + '\n'

    async def upload_resume(self, request: Request, file: UploadFile, name: str, user):
        """校验上传文件，按 Accept 选择普通响应或 NDJSON 进度流，最终返回已保存简历。"""
        raw = await file.read(documents.MAX_UPLOAD + 1)
        suffix = documents.check_upload(file.filename or '', file.content_type or '', raw, allow_doc=True)
        events = self.uploaded_resume_events(user.id, name, file.filename or '简历', raw, suffix)
        if request.headers.get('accept') == 'application/x-ndjson':
            return StreamingResponse(self.stream_resume_upload(events), media_type='application/x-ndjson', headers={'X-Accel-Buffering': 'no'})
        async for event in events:
            if 'resume' in event:
                return event['resume']

    def manual_resume(self, payload: ResumeText, user, session):
        record = self.context.resources.put(session, user, 'resume', {'name': payload.name})
        self.context.resources.put(session, user, 'version', {'resume_id': record.id, 'name': payload.name, 'number': 1, 'status': 'needs_confirmation', 'parse_error': None, **documents.structure(payload.text)}, record.id)
        return self.resume_data(session, user, record)

    def reparse(self, resume_id: UUID, user, session):
        record = self.context.resources.resource(session, user, resume_id, 'resume')
        key = record.payload.get('file_key')
        if not key:
            raise HTTPException(409, '手动简历没有原文件，请直接编辑')
        extracted = documents.extract_detail(self.context.storage.read(key), Path(key).suffix)
        text, error = extracted['text'], extracted['error']
        if error or not text.strip():
            raise HTTPException(422, error or '未提取到文字，请上传清晰文件或手动录入。')
        number = len(self.context.resources.collection(session, user, 'version', record.id)) + 1
        record.payload = {**record.payload, 'updated_at': now()}
        return self.context.resources.put(session, user, 'version', {'resume_id': record.id, 'name': record.payload['name'], 'number': number, 'status': 'parse_failed' if error else 'needs_confirmation', 'parse_error': error, 'extraction_pages': extracted['pages'], **smart_resume.structure(text)}, record.id).payload

    def versions(self, resume_id: UUID, user, session):
        record = self.context.resources.resource(session, user, resume_id, 'resume')
        return [v.payload for v in self.context.resources.collection(session, user, 'version', record.id)]

    def autofill_resume(self, version_id: UUID, user, session):
        version = self.context.resources.resource(session, user, version_id, 'version').payload
        text = version.get('source_text', version['text'])
        if not text.strip():
            raise HTTPException(422, '原始识别文字为空，请先补充真实内容。')
        # Suggestions only: the browser merges against its latest protected draft.
        result = smart_resume.extract(text)
        return {key: result[key] for key in ['content', 'content_evidence', 'source_spans', 'source_ignored_spans', 'suggested_expectations', 'ai_status']}

    def confirm_resume(self, version_id: UUID, payload: ResumeConfirmation, user, session):
        """从指定版本创建已保存版本，保留原文依据、编辑保护和当时的求职期望快照。"""
        old = self.context.resources.resource(session, user, version_id, 'version')
        parent = self.context.resources.resource(session, user, old.parent_id, 'resume')
        parent.payload = {**parent.payload, 'updated_at': now()}
        all_versions = self.context.resources.collection(session, user, 'version', old.parent_id)
        current = documents.structure(payload.text)
        if payload.content is not None:
            source = old.payload.get('source_text', old.payload['text'])
            spans = payload.source_spans if payload.source_spans is not None else old.payload.get('source_spans', {})
            if any(end > len(source) for start, end in spans.values()):
                raise HTTPException(422, '解析来源位置超出原文范围')
            # Keep the same JSON representation in memory and persisted payloads.
            spans = {key: list(span) for key, span in spans.items()}
            current.update(content=payload.content.model_dump(), source_text=source, content_evidence=payload.content_evidence if payload.content_evidence is not None else old.payload.get('content_evidence', {}), source_spans=spans, protected_paths=payload.protected_paths)
        expectations = list(session.scalars(select(JobExpectation).where(JobExpectation.owner_id == user.id).order_by(JobExpectation.slot)))
        current['expectation_snapshot'] = [self.context.services.jobs.expectation_data(row) for row in expectations]
        for previous in all_versions:
            same_protection = payload.content is None or (previous.payload.get('protected_paths', []) == current.get('protected_paths', []) and previous.payload.get('source_spans', {}) == current.get('source_spans', {}))
            if previous.payload.get('based_on') == old.id and previous.payload.get('name') == payload.name and previous.payload.get('text') == payload.text and previous.payload.get('content') == current['content'] and previous.payload.get('expectation_snapshot') == current['expectation_snapshot'] and same_protection:
                return previous.payload
        version_payload = {'resume_id': old.parent_id, 'name': payload.name, 'number': len(all_versions) + 1, 'based_on': old.id, 'status': 'confirmed', 'parse_error': None, 'extraction_pages': old.payload.get('extraction_pages', []), 'ai_status': old.payload.get('ai_status'), **current}
        version_payload['hard_profile'] = extract_resume_hard_profile(version_payload)
        result = self.context.resources.put(session, user, 'version', version_payload, old.parent_id)
        job_matching.prewarm_resume_vector_async(self.context.sessions, user.id, result.payload)
        return result.payload

    def download(self, resume_id: UUID, user, session):
        record = self.context.resources.resource(session, user, resume_id, 'resume')
        key = record.payload.get('file_key')
        if not key:
            raise HTTPException(404, '原文件不存在')
        return self.context.storage.response(key, record.payload['filename'])

    def complete_resume(self, version_id: UUID, payload: ResumeCompletion, user, session):
        return self.save_structured_resume(payload, user, session, version_id)

    def create_structured_resume(self, payload: ResumeCompletion, user, session):
        return self.save_structured_resume(payload, user, session)

    def save_structured_resume(self, payload, user, session, version_id=None):
        """按 request_id 幂等保存分区简历与求职期望；同一请求标识不能复用不同内容。"""
        self.context.services.jobs.lock_expectations(session, user)
        if version_id is not None:
            self.context.resources.resource(session, user, version_id, 'version')
        request = {'version_id': str(version_id) if version_id is not None else None, **payload.model_dump(mode='json')}
        previous = session.scalar(select(Resource).where(Resource.owner_id == user.id, Resource.kind == 'resume_completion', Resource.source_key == str(payload.request_id)))
        if previous:
            if previous.payload['request'] != request:
                raise HTTPException(409, '请勿重复使用不同内容的保存请求')
            return previous.payload['result']
        saved = self.context.services.jobs.apply_expectation_set(payload.expectations, user, session) if payload.expectations is not None else self.context.services.jobs.expectations(user, session)
        if version_id is not None:
            confirmed = self.confirm_resume(version_id, payload.resume, user, session)
        else:
            resume = payload.resume
            if resume.source_spans or resume.content_evidence:
                raise HTTPException(422, '新建手填简历没有解析来源')
            record = self.context.resources.put(session, user, 'resume', {'name': resume.name, 'structured_manual': True})
            current = documents.structure(resume.text)
            current.update(content=resume.content.model_dump(), source_spans={}, content_evidence={},
                           protected_paths=resume.protected_paths, expectation_snapshot=saved)
            version_payload = {
                'resume_id': record.id, 'name': resume.name, 'number': 1,
                'status': 'confirmed', 'parse_error': None, **current,
            }
            version_payload['hard_profile'] = extract_resume_hard_profile(version_payload)
            confirmed = self.context.resources.put(session, user, 'version', version_payload, record.id).payload
            job_matching.prewarm_resume_vector_async(self.context.sessions, user.id, confirmed)
        result = {'version': confirmed, 'expectations': saved}
        receipt = self.context.resources.put(session, user, 'resume_completion', {'request': request, 'result': result}, confirmed['resume_id'])
        receipt.source_key = str(payload.request_id)
        return result

    def delete_resume(self, resume_id: UUID, user, session):
        """删除简历及其关联业务记录，同时清理原文件。"""
        record = self.context.resources.resource(session, user, resume_id, 'resume')
        file_key = record.payload.get('file_key')
        ids = {record.id} | {v.id for v in self.context.resources.collection(session, user, 'version', record.id)}
        records = list(session.scalars(select(Resource).where(Resource.owner_id == user.id)))
        self.context.resources.remove_related(session, user, records, ids)
        session.commit()
        if file_key:
            try:
                self.context.storage.delete(file_key)
            except Exception:
                pass
