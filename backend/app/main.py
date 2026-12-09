"""Application composition root: lifecycle, middleware and module registration."""
import asyncio
import os
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.common.context import AppContext
from app.common.dependencies import build_dependencies
from app.common.identifiers import identifier
from app.common.repository import ResourceRepository
from app.common.storage import file_store
from app.core import config as local_env
from app.core import routes as system_router
from app.core.database import DATA_DIR, Base, database
from app.mcp.server import mount_internal_mcp
from app.modules.administration import question_imports
from app.modules.administration import router as administration_router
from app.modules.administration import service as administration_service
from app.modules.auth import router as auth_router
from app.modules.auth import service as auth_service
from app.modules.diagnosis import router as diagnosis_router
from app.modules.diagnosis import service as diagnosis_service
from app.modules.interviews import question_bank as interview_questions
from app.modules.interviews import router as interviews_router
from app.modules.interviews import service as interviews_service
from app.modules.interviews import voice as voice_interview
from app.modules.jobs import router as jobs_router
from app.modules.jobs import service as jobs_service
from app.modules.jobs import summaries as job_summaries
from app.modules.matching import router as matching_router
from app.modules.matching import service as matching_service
from app.modules.materials import router as materials_router
from app.modules.materials import service as materials_service
from app.modules.resumes import router as resumes_router
from app.modules.resumes import service as resumes_service
from app.modules.users import router as users_router
from app.modules.users import service as users_service


def create_app(database_url=None, storage_path=None):
    """组装独立的应用实例，注册业务模块并管理后台任务生命周期。
    显式传入数据库与存储目录时使用隔离配置；默认启动时读取项目环境变量。"""
    if database_url is None and storage_path is None:
        local_env.load_project_env()
    engine, sessions = database(database_url)
    default_data_dir = Path(os.getenv('DATA_DIR', str(DATA_DIR)))
    storage = file_store(storage_path or default_data_dir / 'files')
    @asynccontextmanager
    async def lifespan(app):
        if database_url is None and storage_path is None:
            local_env.load_project_env()
        # Fresh local installs only. Deployed databases are migrated before startup.
        if os.getenv('AUTO_CREATE_SCHEMA', 'true').lower() == 'true':
            Base.metadata.create_all(engine)
        from app.modules.interviews.agent import graph as interview_agent_graph
        interview_agent_graph.ensure_checkpoint_setup(sessions)
        interview_questions.initialize_lock(sessions)
        coordinator = voice_interview.Coordinator(sessions)
        app.state.coordinator = coordinator
        context.coordinator = coordinator
        worker = asyncio.create_task(coordinator.run())
        importer = question_imports.Worker(sessions)
        import_worker = asyncio.create_task(importer.run())
        summary_worker = asyncio.create_task(job_summaries.worker(sessions))
        try:
            yield
        finally:
            worker.cancel()
            import_worker.cancel()
            summary_worker.cancel()
            await asyncio.gather(worker, import_worker, summary_worker, return_exceptions=True)
            engine.dispose()
    app = FastAPI(title='职途领航 API', version='0.2.0', lifespan=lifespan)
    app.state.sessions = sessions
    app.state.engine = engine
    @app.middleware('http')
    async def request_context(request, call_next):
        request_id = identifier()
        if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
            origin = request.headers.get('origin')
            allowed = {item.strip() for item in os.getenv('ALLOWED_ORIGINS', 'http://127.0.0.1:5173,http://localhost:5173').split(',') if item.strip()}
            if origin and origin not in allowed and origin != str(request.base_url).rstrip('/'):
                return JSONResponse({'detail': '请求来源不受支持', 'request_id': request_id}, status_code=403)
        response = await call_next(request)
        response.headers['X-Request-ID'] = request_id
        response.headers['Cache-Control'] = 'no-store'
        return response
    # 服务和依赖都属于当前应用实例；隔离测试或多实例部署不能共享账号会话与文件目录。
    context = AppContext(sessions, storage, build_dependencies(sessions))
    context.resources = ResourceRepository()
    context.services.auth = auth_service.Service(context)
    context.services.resumes = resumes_service.Service(context)
    context.services.materials = materials_service.Service(context)
    context.services.jobs = jobs_service.Service(context)
    context.services.matching = matching_service.Service(context)
    context.services.interviews = interviews_service.Service(context)
    context.services.administration = administration_service.Service(context)
    context.services.users = users_service.Service(context)
    context.services.diagnosis = diagnosis_service.Service(context)
    auth_router.install(app, context)
    users_router.install(app, context)
    resumes_router.install(app, context)
    diagnosis_router.install(app, context)
    materials_router.install(app, context)
    jobs_router.install(app, context)
    matching_router.install(app, context)
    interviews_router.install(app, context)
    administration_router.install(app, context)
    system_router.install(app, context)
    mount_internal_mcp(app, sessions)
    return app

app = create_app()
