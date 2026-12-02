"""材料模块：识别材料字段、生成核对项并与简历比较。
路由层负责接收参数并接入鉴权与事务依赖，业务处理交给 service。"""
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.modules.materials.schemas import (
    MaterialAutofill,
    MaterialCategory,
    MaterialResumeComparison,
    MaterialText,
)


def install(app, context):
    router = APIRouter()
    service = context.services.materials
    db = context.dependencies.db
    current_user = context.dependencies.current_user
    @router.get('/api/v1/materials')
    def list_materials(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.list_materials(user=user, session=session)

    @router.post('/api/v1/materials', status_code=201)
    async def upload_material(file: UploadFile = File(), category: MaterialCategory = Form('other'), user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return await service.upload_material(file=file, category=category, user=user, session=session)

    @router.post('/api/v1/materials/{material_id}/resume-comparison')
    def compare_material_resume(material_id: UUID, payload: MaterialResumeComparison, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.compare_material_resume(material_id=material_id, payload=payload, user=user, session=session)

    @router.post('/api/v1/materials/{material_id}/autofill')
    def autofill_material(material_id: UUID, payload: MaterialAutofill, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.autofill_material(material_id=material_id, payload=payload, user=user, session=session)

    @router.patch('/api/v1/materials/{material_id}')
    def confirm_material(material_id: UUID, payload: MaterialText, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.confirm_material(material_id=material_id, payload=payload, user=user, session=session)

    @router.post('/api/v1/materials/{material_id}/reparse')
    def reparse_material(material_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.reparse_material(material_id=material_id, user=user, session=session)

    @router.get('/api/v1/materials/{material_id}/file')
    def material_file(material_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.material_file(material_id=material_id, user=user, session=session)

    @router.delete('/api/v1/materials/{material_id}', status_code=204)
    def delete_material(material_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return service.delete_material(material_id=material_id, user=user, session=session)

    app.include_router(router)
