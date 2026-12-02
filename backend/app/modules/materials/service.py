"""材料模块：识别材料字段、生成核对项并与简历比较。
应用服务负责业务流程；共享依赖由当前应用的 AppContext 注入。"""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.common.context import AppContext

from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app.core.database import now
from app.integrations import documents as documents
from app.modules.materials import engine as materials
from app.modules.materials.schemas import (
    MaterialAutofill,
    MaterialCategory,
    MaterialResumeComparison,
    MaterialText,
)


class Service:
    def __init__(self, context: "AppContext"):
        self.context = context

    def material_data(self, record):
        """由原文与已存 AI 字段重建展示字段和校验项，不在读取时重新调用模型。"""
        text, category = record.payload['text'], record.payload['category']
        observed = materials.review_fields(text, category, record.payload.get('ai_fields', []))
        return {**record.payload, 'fields': observed, 'checks': materials.checks(text, category, observed), 'revision': record.revision}

    def extract_material(self, raw, suffix, category):
        """提取原文后尝试模型补充字段，保存解析状态和来源，供用户核对。"""
        result = documents.extract_detail(raw, suffix)
        ai_fields, ai_status = [], None
        if not result['error'] and result['text'].strip():
            ai_fields, ai_status = materials.autofill(result['text'], category)
        return {
            'status': 'parse_failed' if result['error'] else 'needs_confirmation',
            'text': result['text'], 'parse_error': result['error'], 'extraction_pages': result['pages'],
            'ai_fields': ai_fields, 'ai_status': ai_status,
        }

    def material_resume_version(self, session, user, version_id):
        version = self.context.resources.resource(session, user, version_id, 'version').payload
        if version['status'] != 'confirmed' or not version['text'].strip():
            raise HTTPException(422, '请选择已保存的简历版本')
        return version

    def list_materials(self, user, session):
        return [self.material_data(r) for r in self.context.resources.collection(session, user, 'material')]

    async def upload_material(self, file: UploadFile, category: MaterialCategory, user):
        raw = await file.read(documents.MAX_UPLOAD + 1)
        suffix = documents.check_upload(file.filename or '', file.content_type or '', raw)
        if suffix not in {'.pdf', '.png', '.jpg', '.jpeg'}:
            raise HTTPException(415, '就业材料仅支持 PDF、PNG 和 JPEG')
        result = await run_in_threadpool(self.extract_material, raw, suffix, category)
        filename = (file.filename or '材料').replace('\\', '/').split('/')[-1][:200]
        with self.context.sessions() as session:
            record = self.context.resources.put(session, user, 'material', {'name': filename[:120], 'filename': filename, 'category': category, **result})
            key = record.id + suffix
            self.context.storage.put(key, raw)
            record.payload = {**record.payload, 'file_key': key}
            try:
                session.commit()
            except Exception:
                self.context.storage.delete(key)
                raise
            return self.material_data(record)

    def compare_material_resume(self, material_id: UUID, payload: MaterialResumeComparison, user, session):
        """校验简历所有权及保存状态，对材料当前文本与该简历版本进行字段对照。"""
        record = self.context.resources.resource(session, user, material_id, 'material')
        version = self.material_resume_version(session, user, payload.resume_version_id)
        text = record.payload['text'] if payload.text is None else payload.text
        category = payload.category or record.payload['category']
        candidates = record.payload.get('ai_fields', []) if category == record.payload['category'] else []
        return materials.compare_with_resume(text, category, version, candidates)

    def autofill_material(self, material_id: UUID, payload: MaterialAutofill, user, session):
        record = self.context.resources.resource(session, user, material_id, 'material')
        if record.revision != payload.revision:
            raise HTTPException(409, '材料已更新，请刷新后再试')
        text, category = record.payload['text'], record.payload['category']
        if not text.strip():
            raise HTTPException(422, '请先识别或录入材料文字')
        previous = record.payload.get('ai_fields', [])
        ai_fields, ai_status = materials.autofill(text, category, previous)
        status = 'needs_confirmation' if ai_fields != previous else record.payload['status']
        record.payload = {**record.payload, 'ai_fields': ai_fields, 'ai_status': ai_status, 'status': status, 'updated_at': now()}
        session.flush()
        return self.material_data(record)

    def confirm_material(self, material_id: UUID, payload: MaterialText, user, session):
        record = self.context.resources.resource(session, user, material_id, 'material')
        if record.revision != payload.revision:
            raise HTTPException(409, '材料已更新，请刷新后再试')
        updated = {**record.payload, 'name': payload.name, 'text': payload.text, 'category': payload.category, 'status': 'confirmed', 'parse_error': None, 'updated_at': now()}
        if payload.text != record.payload['text'] or payload.category != record.payload['category']:
            updated['ai_status'] = None
            candidates = record.payload.get('ai_fields', []) if payload.category == record.payload['category'] else []
            updated['ai_fields'] = materials.grounded_supplements(payload.text, payload.category, candidates, materials.fields(payload.text))
        if 'resume_version_id' in payload.model_fields_set:
            if payload.resume_version_id is not None:
                version = self.material_resume_version(session, user, payload.resume_version_id)
                updated['resume_version_id'] = version['id']
            else:
                updated.pop('resume_version_id', None)
        record.payload = updated
        session.flush()
        return self.material_data(record)

    def reparse_material(self, material_id: UUID, user, session):
        record = self.context.resources.resource(session, user, material_id, 'material')
        if record.payload['status'] == 'confirmed':
            raise HTTPException(409, '已确认材料不重新解析，请直接修改或上传新材料')
        key = record.payload['file_key']
        result = self.extract_material(self.context.storage.read(key), Path(key).suffix, record.payload['category'])
        record.payload = {**record.payload, **result, 'updated_at': now()}
        session.flush()
        return self.material_data(record)

    def material_file(self, material_id: UUID, user, session):
        record = self.context.resources.resource(session, user, material_id, 'material')
        return self.context.storage.response(record.payload['file_key'], record.payload['filename'])

    def delete_material(self, material_id: UUID, user, session):
        record = self.context.resources.resource(session, user, material_id, 'material')
        file_key = record.payload.get('file_key')
        session.delete(record)
        session.commit()
        if file_key:
            try:
                self.context.storage.delete(file_key)
            except Exception:
                pass
