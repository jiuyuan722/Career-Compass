"""system: HTTP endpoints."""
import os

from fastapi import APIRouter, Depends

from app.integrations import llm, speech


def install(app, context):
    router = APIRouter()
    current_user = context.dependencies.current_user
    @router.get('/api/v1/health')
    def health():
        return {'status': 'ok', 'service': '职途领航'}

    @router.get('/api/v1/config')
    def config(user=Depends(current_user, scope='function')):
        return {**llm.public_config(), 'speech': speech.public_config(), 'default_mode': 'rules', 'shared_jobs_enabled': os.getenv('SHARED_JOBS_ENABLED', 'true').lower() == 'true', 'zzu_publication_enabled': os.getenv('ZZU_PUBLICATION_ENABLED', 'true').lower() == 'true'}

    app.include_router(router)
