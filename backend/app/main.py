"""职途领航: persistent, owner-scoped MVP API."""
import hashlib
import asyncio
import base64
import hmac
import json
import os
import re
import secrets
from collections import Counter
from queue import Queue
from threading import Thread, Event
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import AliasChoices, BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, select, update, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from starlette.concurrency import run_in_threadpool
from .database import Base, DATA_DIR, JobExpectation, JobSyncRun, LoginSession, Resource, SharedJob, User, VoiceSession, VoiceSubmission, database, now
from . import adaptive_interview, analysis, career_profile, documents, job_filters, job_roles, local_env, materials, llm, resume_diagnosis, smart_resume
from . import speech, voice_interview, interview_v2, interview_questions, admin_workspace, question_imports, job_matching, job_summaries
from .database import MatchingArtifact
from .admin_audit import audit
from .sources import zzu
from .storage import file_store
from .resume_content import ResumeContent, render as render_resume

class Account(BaseModel):
    username: str = Field(min_length=3, max_length=254, validation_alias=AliasChoices('username', 'email'))
    password: str = Field(min_length=10, max_length=128)
    name: str = Field(default='同学', min_length=1, max_length=80)
    role: Literal['student', 'admin'] | None = None
    @field_validator('username')
    @classmethod
    def account_format(cls, v):
        v = v.strip().lower()
        if len(v) < 3 or not re.fullmatch(r'[\w.@+-]+', v):
            raise ValueError('账号至少 3 位，可使用中文、字母、数字及 _ . @ + -，不能含空格')
        return v
    @field_validator('name')
    @classmethod
    def nonblank_name(cls, v):
        if not v.strip():
            raise ValueError('姓名不能为空')
        return v.strip()
class PasswordChange(BaseModel):
    password: str = Field(min_length=10, max_length=128)
    current_password: str = Field(default='', max_length=128)
class PersonalInfoChange(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    age: int | None = Field(default=None, ge=1, le=120, strict=True)
    gender: Literal['', '男', '女', '不愿透露'] = ''
    university: str = Field(default='', max_length=200)
    education: Literal['', '高中及以下', '中专/中职', '大专', '本科', '硕士', '博士', '其他'] = ''
    @field_validator('name')
    @classmethod
    def valid_name(cls, value):
        return Account.nonblank_name(value)
    @field_validator('university')
    @classmethod
    def trim_university(cls, value):
        return value.strip()

class ProfileChange(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    username: str = Field(min_length=3, max_length=254)
    current_password: str = Field(default='', max_length=128)
    avatar: str | None = Field(default=None, max_length=200000)
    @field_validator('name')
    @classmethod
    def valid_name(cls, value):
        return Account.nonblank_name(value)
    @field_validator('username')
    @classmethod
    def valid_account(cls, value):
        return Account.account_format(value)
    @field_validator('avatar')
    @classmethod
    def valid_avatar(cls, value):
        if not value:
            return None
        try:
            from io import BytesIO
            from PIL import Image
            if not value.startswith('data:image/jpeg;base64,'):
                raise ValueError('头像需为 JPEG 图片')
            raw = base64.b64decode(value.split(',', 1)[1], validate=True)
            with Image.open(BytesIO(raw)) as image:
                if image.format != 'JPEG' or max(image.size) > 512:
                    raise ValueError('头像尺寸过大')
                image.verify()
        except Exception:
            raise ValueError('头像格式无效，请重新选择图片') from None
        return value

class ResumeText(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=40000)
    @field_validator('name', 'text')
    @classmethod
    def nonblank(cls, v):
        if not v.strip():
            raise ValueError('内容不能为空')
        return v.strip()
class Requirement(BaseModel):
    label: str = Field(min_length=1, max_length=2000)
    category: Literal['skill', 'experience', 'education', 'other'] = 'skill'
    required: bool = True
    source: str = Field(min_length=1, max_length=4000)
class ResumeConfirmation(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    text: str = Field(default='', max_length=40000)
    content: ResumeContent | None = None
    source_spans: dict[str, tuple[int, int]] | None = None
    content_evidence: dict[str, str] | None = None
    protected_paths: list[str] = Field(default_factory=list, max_length=1000)
    @model_validator(mode='after')
    def current_content(self):
        self.name = self.name.strip()
        self.text = render_resume(self.content) if self.content is not None else self.text.strip()
        if not self.name or not self.text or len(self.text) > 40000:
            raise ValueError('请填写简历名称和实际简历内容，内容不得超过 40,000 字')
        if self.content_evidence and (len(self.content_evidence) > 2000 or sum(len(key) + len(value) for key, value in self.content_evidence.items()) > 160000):
            raise ValueError('解析依据过大')
        if self.source_spans and (len(self.source_spans) > 4000 or any(len(key) > 200 or start < 0 or end <= start for key, (start, end) in self.source_spans.items())):
            raise ValueError('解析来源位置无效')
        if any(len(path) > 200 for path in self.protected_paths):
            raise ValueError('编辑标记无效')
        return self
MaterialCategory = Literal['education', 'certificate', 'internship', 'agreement', 'other']


class MaterialText(ResumeText):
    category: MaterialCategory = 'other'
    revision: int = Field(ge=1)
    resume_version_id: UUID | None = None


class MaterialResumeComparison(BaseModel):
    resume_version_id: UUID
    text: str | None = Field(default=None, max_length=40000)
    category: MaterialCategory | None = None


class MaterialAutofill(BaseModel):
    revision: int = Field(ge=1)


class JobInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    company: str = Field(default='', max_length=120)
    location: str = Field(default='', max_length=120)
    description: str = Field(min_length=1, max_length=20000)
    requirements: list[Requirement] | None = Field(default=None, max_length=30)
    confirmed: bool = False
    revision: int | None = None
class MatchInput(BaseModel):
    resume_version_id: UUID
    job_id: UUID
    mode: Literal['rules', 'model'] = 'rules'
class ResumeDiagnosisInput(BaseModel):
    resume_version_id: UUID
    mode: Literal['rules', 'model'] = 'model'
class InterviewStart(MatchInput):
    target_minutes: int = Field(default=40, ge=5, le=90)
    interaction: Literal['text', 'voice'] = 'text'
    voice_consent: bool = False
    @model_validator(mode='after')
    def voice_requires_consent(self):
        if self.interaction == 'voice' and (not self.voice_consent or self.mode != 'model'):
            raise ValueError('语音面试需同意音频处理并使用真实 AI 模型')
        return self
class AdminJobInput(BaseModel):
    matching_profile: job_matching.Profile | None = None
    matching_profile_hash: str | None = None
    title: str = Field(min_length=1, max_length=120)
    company: str = Field(default='', max_length=120)
    location: str = Field(default='', max_length=120)
    salary: str = Field(default='', max_length=120)
    category: Literal['full_time', 'internship', 'part_time', 'unspecified', 'unknown']
    description: str = Field(min_length=1, max_length=20000)
    education: str = Field(default='', max_length=300)
    major: str = Field(default='', max_length=500)
    industry: str = Field(default='', max_length=200)
    job_function: str = Field(default='', max_length=200)
    experience: str = Field(default='', max_length=200)
    source_url: str = Field(min_length=1, max_length=1000)
    status: Literal['needs_review', 'published', 'inactive'] = 'needs_review'
    revision: int | None = None
class JobFilters(BaseModel):
    expectation_id: UUID | None = None
    expectation_ids: list[UUID] = Field(default_factory=list, max_length=5)
    locations: list[str] = Field(default_factory=list, max_length=50)
    positions: list[str] = Field(default_factory=list, max_length=50)
    categories: list[Literal['full_time', 'internship', 'part_time']] = Field(default_factory=list, max_length=3)
    industries: list[str] = Field(default_factory=list, max_length=50)
    job_functions: list[str] = Field(default_factory=list, max_length=50)
    majors: list[str] = Field(default_factory=list, max_length=50)
    location: str = Field(default='', max_length=120)
    category: Literal['all', 'full_time', 'internship', 'part_time'] = 'all'
    education: Literal['', '中专', '高中', '大专', '本科', '硕士', '博士'] = ''
    min_salary: int = Field(default=0, ge=0, le=1000000)
    keyword: str = Field(default='', max_length=120)
    industry: str = Field(default='', max_length=200)
    job_function: str = Field(default='', max_length=200)
    major: str = Field(default='', max_length=200)
    published_days: Literal[0, 3, 7, 30, 90] = 0
    @field_validator('locations', 'positions', 'industries', 'job_functions', 'majors')
    @classmethod
    def clean_choices(cls, values):
        if any(not value.strip() or len(value) > 200 for value in values):
            raise ValueError('选项不能为空或超过 200 字')
        return list(dict.fromkeys(value.strip() for value in values))
    @model_validator(mode='after')
    def no_conflicting_legacy_choices(self):
        if self.expectation_id and self.expectation_ids:
            raise ValueError('不能同时指定单组和多组期望')
        for plural, singular in [('locations', 'location'), ('categories', 'category'), ('industries', 'industry'), ('job_functions', 'job_function'), ('majors', 'major')]:
            if getattr(self, plural) and getattr(self, singular) not in ('', 'all'):
                raise ValueError('同一条件不能同时使用旧单值和新多选参数')
        return self
class RecommendationInput(JobFilters):
    resume_version_id: UUID
class ExpectationInput(BaseModel):
    filters: JobFilters = Field(default_factory=JobFilters)
    revision: int | None = None
    @model_validator(mode='after')
    def template_only(self):
        if self.filters.expectation_id or self.filters.expectation_ids or self.filters.keyword.strip():
            raise ValueError('期望只保存筛选条件，不绑定其他期望或搜索关键词')
        return self
class Answer(BaseModel):
    answer: str = Field(min_length=1, max_length=10000)
    question_index: int = Field(ge=0)
    active_seconds: float = Field(default=0, ge=0, le=3600)
class InterviewFinish(BaseModel):
    question_index: int = Field(ge=0)
    active_seconds: float = Field(default=0, ge=0, le=3600)
class InterviewExtend(InterviewFinish):
    minutes: int = Field(default=10, ge=5, le=30)
class ExpectationRevision(BaseModel):
    id: UUID
    revision: int = Field(ge=1)
class ExpectationItem(ExpectationInput):
    id: UUID
class ExpectationSet(BaseModel):
    request_id: UUID
    base: list[ExpectationRevision] = Field(max_length=5)
    items: list[ExpectationItem] = Field(max_length=5)
    @model_validator(mode='after')
    def unique_records(self):
        if len({item.id for item in self.items}) != len(self.items) or len({item.id for item in self.base}) != len(self.base):
            raise ValueError('期望记录不可重复')
        return self

class ResumeCompletion(BaseModel):
    request_id: UUID
    resume: ResumeConfirmation
    expectations: ExpectationSet | None = None

    @model_validator(mode='before')
    @classmethod
    def visible_content_only(cls, data):
        if isinstance(data, dict):
            resume = data.get('resume')
            if not isinstance(resume, dict) or not isinstance(resume.get('content'), dict):
                raise ValueError('请填写分区简历内容')
            data = {**data, 'resume': {**resume, 'content': {**resume['content'], 'other': ''}}}
        return data

def identifier():
    return str(uuid4())
def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    value = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600000).hex()
    return salt + ':' + value

def create_app(database_url=None, storage_path=None):
    if database_url is None and storage_path is None:
        local_env.load_project_env()
    engine, sessions = database(database_url)
    storage = file_store(storage_path or DATA_DIR / 'files')
    @asynccontextmanager
    async def lifespan(app):
        if database_url is None and storage_path is None:
            local_env.load_project_env()
        # Fresh local installs only. Deployed databases are migrated before startup.
        if os.getenv('AUTO_CREATE_SCHEMA', 'true').lower() == 'true':
            Base.metadata.create_all(engine)
        interview_questions.initialize_lock(sessions)
        coordinator = voice_interview.Coordinator(sessions)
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
            allowed = set(os.getenv('ALLOWED_ORIGINS', 'http://127.0.0.1:5173,http://localhost:5173').split(','))
            if origin and origin not in allowed and origin != str(request.base_url).rstrip('/'):
                return JSONResponse({'detail': '请求来源不受支持', 'request_id': request_id}, status_code=403)
        response = await call_next(request)
        response.headers['X-Request-ID'] = request_id
        response.headers['Cache-Control'] = 'no-store'
        return response
    def db():
        with sessions() as session:
            try:
                yield session
                session.commit()
            except StaleDataError:
                session.rollback()
                raise HTTPException(409, '数据已更新，请刷新后再试')
    def current_user(request: Request, session=Depends(db, scope='function')):
        token = request.cookies.get('career_session', '')
        login = session.get(LoginSession, hashlib.sha256(token.encode()).hexdigest())
        if not login or login.expires_at <= now():
            raise HTTPException(401, '请先登录')
        user = session.get(User, login.owner_id)
        if user is None or not user.enabled:
            raise HTTPException(401, '请先登录')
        if user.must_change_password and request.url.path not in {'/api/v1/auth/me', '/api/v1/auth/logout', '/api/v1/auth/password'}:
            raise HTTPException(403, '请先修改临时密码')
        if user.is_admin and not request.url.path.startswith(('/api/v1/admin/', '/api/v1/auth/', '/api/v1/config')):
            raise HTTPException(403, '管理员账号仅用于后台管理，请使用用户账号访问学生功能')
        return user
    def require_admin(user=Depends(current_user)):
        if not user.is_admin:
            raise HTTPException(403, '此功能仅限内部管理员')
        return user
    def resource(session, owner, rid, kind):
        result = session.scalar(select(Resource).where(Resource.id == str(rid), Resource.owner_id == owner.id, Resource.kind == kind))
        if result is None:
            raise HTTPException(404, '记录不存在')
        return result
    def collection(session, owner, kind, parent=None):
        query = select(Resource).where(Resource.owner_id == owner.id, Resource.kind == kind)
        if parent is not None:
            query = query.where(Resource.parent_id == parent)
        return list(session.scalars(query.order_by(Resource.created_at.desc(), Resource.id)))
    def put(session, user, kind, payload, parent=None):
        payload = {'id': identifier(), 'created_at': now(), **payload}
        record = Resource(id=payload['id'], owner_id=user.id, kind=kind, parent_id=parent, payload=payload)
        session.add(record)
        session.flush()
        return record
    def resume_data(session, user, record):
        return {**record.payload, 'versions': [v.payload for v in collection(session, user, 'version', record.id)]}
    def start_session(session, user, response):
        user.last_login_at = now()
        token = secrets.token_urlsafe(32)
        session.add(LoginSession(token_hash=hashlib.sha256(token.encode()).hexdigest(), owner_id=user.id, expires_at=(datetime.now(timezone.utc) + timedelta(days=7)).isoformat()))
        response.set_cookie('career_session', token, httponly=True, samesite='strict', secure=os.getenv('COOKIE_SECURE', 'false').lower() == 'true', max_age=604800, path='/')
        return {'id': user.id, 'name': user.name, 'email': user.email}
    def confirmed_inputs(session, user, payload):
        version = resource(session, user, payload.resume_version_id, 'version').payload
        job = resource(session, user, payload.job_id, 'job').payload
        if version['status'] != 'confirmed' or job['status'] != 'confirmed':
            raise HTTPException(409, '请先确认简历版本和岗位要求')
        analysis.metadata(payload.mode)
        return version, job
    def interview_inputs(session, user, payload):
        version = resource(session, user, payload.resume_version_id, 'version').payload
        job = resource(session, user, payload.job_id, 'job').payload
        if not version.get('text', '').strip() or not job.get('description', '').strip():
            raise HTTPException(409, '简历或岗位缺少可用内容')
        return version, job
    def public_user(user):
        # Keep the legacy storage key/API field so existing accounts and databases remain usable.
        return {'id': user.id, 'name': user.name, 'username': user.email, 'email': user.email, 'is_admin': user.is_admin,
                'must_change_password': user.must_change_password, 'avatar': user.avatar, 'personal_info': user.personal_info or {}}
    def catalogue_visible(job):
        return (job.get('status') == 'published' and job.get('active') and
                (not os.getenv('JOB_CATALOGUE_NAME') or job.get('database_name') == os.getenv('JOB_CATALOGUE_NAME')) and
                (urlsplit(job.get('source_url', '')).hostname != 'job.zzu.edu.cn' or
                 os.getenv('ZZU_PUBLICATION_ENABLED', 'true').lower() == 'true'))
    def expectation_row(session, user, expectation_id):
        row = session.get(JobExpectation, str(expectation_id))
        if row is None or row.owner_id != user.id:
            raise HTTPException(404, '求职期望不存在')
        return row
    def expectation_data(row):
        return {'id': row.id, 'filters': row.filters, 'revision': row.revision, 'created_at': row.created_at, 'updated_at': row.updated_at}
    def lock_expectations(session, user):
        # Serialize changes to one user's collection, including empty collections.
        # A no-op owner update acquires a write lock on both SQLite and PostgreSQL.
        session.execute(update(User).where(User.id == user.id).values(name=User.name))
    def resolved_filters(session, user, payload):
        filters = JobFilters.model_validate(payload.model_dump())
        if filters.expectation_id:
            row = expectation_row(session, user, filters.expectation_id)
            direct = filters.model_dump(exclude={'expectation_id', 'keyword'})
            if direct != JobFilters().model_dump(exclude={'expectation_id', 'keyword'}):
                raise HTTPException(422, '使用求职期望时，请勿同时传入其他筛选条件')
            filters = JobFilters.model_validate({**row.filters, 'expectation_id': row.id, 'keyword': filters.keyword})
        return filters
    def filter_groups(session, user, payload):
        if not payload.expectation_ids:
            return [resolved_filters(session, user, payload)], []
        direct = payload.model_dump(exclude={'expectation_id', 'expectation_ids', 'keyword', 'resume_version_id'})
        if direct != JobFilters().model_dump(exclude={'expectation_id', 'expectation_ids', 'keyword'}):
            raise HTTPException(422, '使用求职期望时，请勿同时传入其他筛选条件')
        rows = [expectation_row(session, user, value) for value in dict.fromkeys(payload.expectation_ids)]
        return [JobFilters.model_validate({**row.filters, 'keyword': payload.keyword}) for row in rows], [expectation_data(row) for row in rows]
    def sync_zzu(run_id, sessions, limit_per_category):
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
    @app.get('/api/v1/health')
    def health():
        return {'status': 'ok', 'service': '职途领航'}
    @app.get('/api/v1/config')
    def config(user=Depends(current_user, scope='function')):
        return {**llm.public_config(), 'speech': speech.public_config(), 'default_mode': 'rules', 'shared_jobs_enabled': os.getenv('SHARED_JOBS_ENABLED', 'true').lower() == 'true', 'zzu_publication_enabled': os.getenv('ZZU_PUBLICATION_ENABLED', 'true').lower() == 'true'}
    @app.post('/api/v1/speech/preflight/tts')
    async def speech_preflight_tts(user=Depends(current_user, scope='function')):
        config = speech.resolve()
        audio = bytearray()
        try:
            async for chunk in speech.synthesize(speech.PREFLIGHT_TTS_TEXT, config):
                audio.extend(chunk)
                if len(audio) > 2 * 1024 * 1024:
                    raise HTTPException(503, '语音测试响应过大，请稍后重试。')
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, '语音播报服务暂不可用，请检查模型权限、地域和网络。') from None
        if not audio or len(audio) % 2:
            raise HTTPException(503, '语音播报服务未返回有效音频。')
        return {'sample_rate': 16000, 'audio_base64': base64.b64encode(audio).decode('ascii')}
    @app.post('/api/v1/speech/preflight/asr')
    async def speech_preflight_asr(request: Request, user=Depends(current_user, scope='function')):
        pcm = await request.body()
        if len(pcm) > 320000:
            raise HTTPException(413, '设备检测录音不能超过 10 秒。')
        if len(pcm) < 3200 or len(pcm) % 2:
            raise HTTPException(422, '请朗读测试句后再提交检测。')
        try:
            transcript = await speech.recognize_audio(pcm, speech.resolve())
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, '语音识别服务暂不可用，请检查模型权限、地域和网络。') from None
        return {'transcript': transcript}
    @app.post('/api/v1/auth/register', status_code=201)
    def register(payload: Account, response: Response, session=Depends(db, scope='function')):
        if payload.role == 'admin':
            raise HTTPException(403, '管理员账号由本地运维创建，不开放注册')
        user = User(id=identifier(), email=payload.username, name=payload.name, password_hash=password_hash(payload.password))
        session.add(user)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, '该账号已注册')
        start_session(session, user, response)
        return public_user(user)
    @app.post('/api/v1/auth/login')
    def login(payload: Account, response: Response, session=Depends(db, scope='function')):
        user = session.scalar(select(User).where(User.email == payload.username))
        stored = user.password_hash if user else password_hash('dummy-verification-password')
        if not hmac.compare_digest(password_hash(payload.password, stored.split(':')[0]), stored) or not user:
            raise HTTPException(401, '账号或密码不正确')
        if payload.role is not None and (payload.role == 'admin') != user.is_admin:
            raise HTTPException(403, '账号身份与登录入口不符，请切换用户或管理员登录')
        if not user.enabled:
            raise HTTPException(403, '账号已停用，请联系管理员')
        start_session(session, user, response)
        return public_user(user)
    @app.get('/api/v1/auth/me')
    def me(user=Depends(current_user, scope='function')):
        return public_user(user)
    @app.patch('/api/v1/auth/personal-info')
    def update_personal_info(payload: PersonalInfoChange, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        user.name = payload.name
        user.personal_info = payload.model_dump(exclude={'name'})
        return public_user(user)
    @app.patch('/api/v1/auth/profile')
    def update_profile(payload: ProfileChange, response: Response, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        if payload.username != user.email:
            if not hmac.compare_digest(password_hash(payload.current_password, user.password_hash.split(':')[0]), user.password_hash):
                raise HTTPException(403, '当前密码不正确')
            if session.scalar(select(User.id).where(User.email == payload.username, User.id != user.id)):
                raise HTTPException(409, '该账号已被使用')
            user.email = payload.username
            session.execute(delete(LoginSession).where(LoginSession.owner_id == user.id))
            start_session(session, user, response)
        user.name = payload.name
        user.avatar = payload.avatar
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, '该账号已被使用') from None
        return public_user(user)
    @app.post('/api/v1/auth/password')
    def change_password(payload: PasswordChange, response: Response, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        # The authenticated session is required; reset-password invalidates all older sessions.
        if not user.must_change_password and not hmac.compare_digest(password_hash(payload.current_password, user.password_hash.split(':')[0]), user.password_hash):
            raise HTTPException(403, '当前密码不正确')
        if hmac.compare_digest(password_hash(payload.password, user.password_hash.split(':')[0]), user.password_hash):
            raise HTTPException(422, '新密码不能与临时密码相同')
        user.password_hash = password_hash(payload.password)
        user.must_change_password = False
        session.execute(delete(LoginSession).where(LoginSession.owner_id == user.id))
        start_session(session, user, response)
        return public_user(user)
    @app.post('/api/v1/auth/logout', status_code=204)
    def logout(request: Request, response: Response, session=Depends(db, scope='function')):
        token = request.cookies.get('career_session', '')
        session.execute(delete(LoginSession).where(LoginSession.token_hash == hashlib.sha256(token.encode()).hexdigest()))
        response.delete_cookie('career_session', path='/')
    @app.get('/api/v1/resumes')
    def list_resumes(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return [resume_data(session, user, r) for r in collection(session, user, 'resume')]
    def save_uploaded_resume(owner_id, name, original_name, raw, suffix, extracted, structured):
        with sessions() as session:
            owner = session.get(User, owner_id)
            if owner is None:
                raise HTTPException(401, '请先登录')
            record = put(session, owner, 'resume', {'name': name.strip()[:120] or '新简历'})
            filename = record.id + suffix
            storage.put(filename, raw)
            record.payload = {**record.payload, 'file_key': filename, 'filename': original_name.replace('\\', '/').split('/')[-1]}
            try:
                put(session, owner, 'version', {'resume_id': record.id, 'name': record.payload['name'], 'number': 1, 'status': 'confirmed', 'auto_saved': True, 'parse_error': None, 'extraction_pages': extracted['pages'], **structured}, record.id)
                result = resume_data(session, owner, record)
                session.commit()
            except Exception:
                storage.delete(filename)
                raise
            return result

    async def uploaded_resume_events(owner_id, name, original_name, raw, suffix):
        yield {'progress': 25}
        extracted = await run_in_threadpool(documents.extract_detail, raw, suffix)
        text, error = extracted['text'], extracted['error']
        if error or not text.strip():
            raise HTTPException(422, error or '未提取到文字，请上传清晰文件或手动录入。')
        yield {'progress': 50}
        structured = await run_in_threadpool(smart_resume.structure, text)
        yield {'progress': 75}
        resume = await run_in_threadpool(save_uploaded_resume, owner_id, name, original_name, raw, suffix, extracted, structured)
        yield {'progress': 100, 'resume': resume}

    async def stream_resume_upload(events):
        try:
            async for event in events:
                yield json.dumps(event, ensure_ascii=False) + '\n'
        except HTTPException as error:
            yield json.dumps({'detail': error.detail}, ensure_ascii=False) + '\n'

    @app.post('/api/v1/resumes', status_code=201)
    async def upload_resume(request: Request, file: UploadFile = File(), name: str = Form('新简历'), user=Depends(current_user, scope='function')):
        """Opt in with Accept: application/x-ndjson for completed-step updates and the saved resume."""
        raw = await file.read(documents.MAX_UPLOAD + 1)
        suffix = documents.check_upload(file.filename or '', file.content_type or '', raw, allow_doc=True)
        events = uploaded_resume_events(user.id, name, file.filename or '简历', raw, suffix)
        if request.headers.get('accept') == 'application/x-ndjson':
            return StreamingResponse(stream_resume_upload(events), media_type='application/x-ndjson', headers={'X-Accel-Buffering': 'no'})
        async for event in events:
            if 'resume' in event:
                return event['resume']
    @app.post('/api/v1/resumes/text', status_code=201)
    def manual_resume(payload: ResumeText, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = put(session, user, 'resume', {'name': payload.name})
        put(session, user, 'version', {'resume_id': record.id, 'name': payload.name, 'number': 1, 'status': 'needs_confirmation', 'parse_error': None, **documents.structure(payload.text)}, record.id)
        return resume_data(session, user, record)
    @app.post('/api/v1/resumes/{resume_id}/reparse', status_code=201)
    def reparse(resume_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, resume_id, 'resume')
        key = record.payload.get('file_key')
        if not key:
            raise HTTPException(409, '手动简历没有原文件，请直接编辑')
        extracted = documents.extract_detail(storage.read(key), Path(key).suffix)
        text, error = extracted['text'], extracted['error']
        if error or not text.strip():
            raise HTTPException(422, error or '未提取到文字，请上传清晰文件或手动录入。')
        number = len(collection(session, user, 'version', record.id)) + 1
        record.payload = {**record.payload, 'updated_at': now()}
        return put(session, user, 'version', {'resume_id': record.id, 'name': record.payload['name'], 'number': number, 'status': 'parse_failed' if error else 'needs_confirmation', 'parse_error': error, 'extraction_pages': extracted['pages'], **smart_resume.structure(text)}, record.id).payload
    @app.get('/api/v1/resumes/{resume_id}/versions')
    def versions(resume_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, resume_id, 'resume')
        return [v.payload for v in collection(session, user, 'version', record.id)]
    @app.post('/api/v1/resume-versions/{version_id}/autofill', response_model=smart_resume.AutofillResult, summary='按原始文字智能提取简历候选，不修改已保存内容')
    def autofill_resume(version_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        version = resource(session, user, version_id, 'version').payload
        text = version.get('source_text', version['text'])
        if not text.strip():
            raise HTTPException(422, '原始识别文字为空，请先补充真实内容。')
        # Suggestions only: the browser merges against its latest protected draft.
        result = smart_resume.extract(text)
        return {key: result[key] for key in ['content', 'content_evidence', 'source_spans', 'source_ignored_spans', 'suggested_expectations', 'ai_status']}
    @app.patch('/api/v1/resume-versions/{version_id}', status_code=201)
    def confirm_resume(version_id: UUID, payload: ResumeConfirmation, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        old = resource(session, user, version_id, 'version')
        parent = resource(session, user, old.parent_id, 'resume')
        parent.payload = {**parent.payload, 'updated_at': now()}
        all_versions = collection(session, user, 'version', old.parent_id)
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
        current['expectation_snapshot'] = [expectation_data(row) for row in expectations]
        for previous in all_versions:
            same_protection = payload.content is None or (previous.payload.get('protected_paths', []) == current.get('protected_paths', []) and previous.payload.get('source_spans', {}) == current.get('source_spans', {}))
            if previous.payload.get('based_on') == old.id and previous.payload.get('name') == payload.name and previous.payload.get('text') == payload.text and previous.payload.get('content') == current['content'] and previous.payload.get('expectation_snapshot') == current['expectation_snapshot'] and same_protection:
                return previous.payload
        result = put(session, user, 'version', {'resume_id': old.parent_id, 'name': payload.name, 'number': len(all_versions) + 1, 'based_on': old.id, 'status': 'confirmed', 'parse_error': None, 'extraction_pages': old.payload.get('extraction_pages', []), 'ai_status': old.payload.get('ai_status'), **current}, old.parent_id)
        return result.payload
    @app.get('/api/v1/resumes/{resume_id}/file')
    def download(resume_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, resume_id, 'resume')
        key = record.payload.get('file_key')
        if not key:
            raise HTTPException(404, '原文件不存在')
        return storage.response(key, record.payload['filename'])
    @app.post('/api/v1/resume-versions/{version_id}/complete', status_code=201)
    def complete_resume(version_id: UUID, payload: ResumeCompletion, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return save_structured_resume(payload, user, session, version_id)
    @app.post('/api/v1/resumes/structured', status_code=201)
    def create_structured_resume(payload: ResumeCompletion, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return save_structured_resume(payload, user, session)
    def save_structured_resume(payload, user, session, version_id=None):
        lock_expectations(session, user)
        if version_id is not None:
            resource(session, user, version_id, 'version')
        request = {'version_id': str(version_id) if version_id is not None else None, **payload.model_dump(mode='json')}
        previous = session.scalar(select(Resource).where(Resource.owner_id == user.id, Resource.kind == 'resume_completion', Resource.source_key == str(payload.request_id)))
        if previous:
            if previous.payload['request'] != request:
                raise HTTPException(409, '请勿重复使用不同内容的保存请求')
            return previous.payload['result']
        saved = apply_expectation_set(payload.expectations, user, session) if payload.expectations is not None else expectations(user, session)
        if version_id is not None:
            confirmed = confirm_resume(version_id, payload.resume, user, session)
        else:
            resume = payload.resume
            if resume.source_spans or resume.content_evidence:
                raise HTTPException(422, '新建手填简历没有解析来源')
            record = put(session, user, 'resume', {'name': resume.name, 'structured_manual': True})
            current = documents.structure(resume.text)
            current.update(content=resume.content.model_dump(), source_spans={}, content_evidence={},
                           protected_paths=resume.protected_paths, expectation_snapshot=saved)
            confirmed = put(session, user, 'version', {
                'resume_id': record.id, 'name': resume.name, 'number': 1,
                'status': 'confirmed', 'parse_error': None, **current,
            }, record.id).payload
        result = {'version': confirmed, 'expectations': saved}
        receipt = put(session, user, 'resume_completion', {'request': request, 'result': result}, confirmed['resume_id'])
        receipt.source_key = str(payload.request_id)
        return result
    def remove_related(session, user, records, ids):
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
    @app.delete('/api/v1/resumes/{resume_id}', status_code=204)
    def delete_resume(resume_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, resume_id, 'resume')
        ids = {record.id} | {v.id for v in collection(session, user, 'version', record.id)}
        records = list(session.scalars(select(Resource).where(Resource.owner_id == user.id)))
        remove_related(session, user, records, ids)
        if record.payload.get('file_key'):
            storage.delete(record.payload['file_key'])
    @app.post('/api/v1/resume-versions/{version_id}/career-profile', response_model=career_profile.SavedCareerProfile)
    def generate_career_profile(version_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        version = resource(session, user, version_id, 'version')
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
            saved = resource(session, user, version_id, 'version').payload.get('career_profile')
            if saved is None:
                raise HTTPException(409, '简历已更新，请重试。') from None
            return saved
        return profile
    @app.post('/api/v1/resume-diagnoses', status_code=201)
    def create_resume_diagnosis(payload: ResumeDiagnosisInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        version = resource(session, user, payload.resume_version_id, 'version').payload
        if not version.get('text', '').strip():
            raise HTTPException(409, version.get('parse_error') or '简历没有可读内容，请先补充。')
        for row in collection(session, user, 'resume_diagnosis', version['resume_id']):
            previous = row.payload
            snapshot = previous.get('resume_snapshot', {})
            if (previous.get('resume_version_id') == version['id']
                    and previous.get('mode') == payload.mode
                    and snapshot.get('text') == version.get('text')
                    and snapshot.get('content') == version.get('content')):
                return previous
        config = llm.resolve() if payload.mode == 'model' else None
        result = resume_diagnosis.diagnose(version, payload.mode, config)
        return put(session, user, 'resume_diagnosis', {'resume_version_id': version['id'],
            'resume_snapshot': version, 'provider': config.provider if config else 'rules',
            'model': config.model if config else 'basic-v1', 'diagnosis_version': 'resume-diagnosis-v1', **result},
            version['resume_id']).payload
    @app.get('/api/v1/resume-diagnoses')
    def list_resume_diagnoses(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return [row.payload for row in collection(session, user, 'resume_diagnosis')]
    @app.get('/api/v1/resume-diagnoses/{diagnosis_id}')
    def get_resume_diagnosis(diagnosis_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return resource(session, user, diagnosis_id, 'resume_diagnosis').payload
    @app.delete('/api/v1/resume-diagnoses/{diagnosis_id}', status_code=204)
    def delete_resume_diagnosis(diagnosis_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        session.delete(resource(session, user, diagnosis_id, 'resume_diagnosis'))
    def material_data(record):
        text, category = record.payload['text'], record.payload['category']
        observed = materials.review_fields(text, category, record.payload.get('ai_fields', []))
        return {**record.payload, 'fields': observed, 'checks': materials.checks(text, category, observed), 'revision': record.revision}
    def extract_material(raw, suffix, category):
        result = documents.extract_detail(raw, suffix)
        ai_fields, ai_status = [], None
        if not result['error'] and result['text'].strip():
            ai_fields, ai_status = materials.autofill(result['text'], category)
        return {
            'status': 'parse_failed' if result['error'] else 'needs_confirmation',
            'text': result['text'], 'parse_error': result['error'], 'extraction_pages': result['pages'],
            'ai_fields': ai_fields, 'ai_status': ai_status,
        }
    def material_resume_version(session, user, version_id):
        version = resource(session, user, version_id, 'version').payload
        if version['status'] != 'confirmed' or not version['text'].strip():
            raise HTTPException(422, '请选择已保存的简历版本')
        return version
    @app.get('/api/v1/materials')
    def list_materials(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return [material_data(r) for r in collection(session, user, 'material')]
    @app.post('/api/v1/materials', status_code=201)
    async def upload_material(file: UploadFile = File(), category: MaterialCategory = Form('other'), user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        raw = await file.read(documents.MAX_UPLOAD + 1)
        suffix = documents.check_upload(file.filename or '', file.content_type or '', raw)
        if suffix not in {'.pdf', '.png', '.jpg', '.jpeg'}:
            raise HTTPException(415, '就业材料仅支持 PDF、PNG 和 JPEG')
        result = await run_in_threadpool(extract_material, raw, suffix, category)
        filename = (file.filename or '材料').replace('\\', '/').split('/')[-1][:200]
        record = put(session, user, 'material', {'name': filename[:120], 'filename': filename, 'category': category, **result})
        key = record.id + suffix
        storage.put(key, raw)
        record.payload = {**record.payload, 'file_key': key}
        try:
            session.commit()
        except Exception:
            storage.delete(key)
            raise
        return material_data(record)
    @app.post('/api/v1/materials/{material_id}/resume-comparison')
    def compare_material_resume(material_id: UUID, payload: MaterialResumeComparison, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, material_id, 'material')
        version = material_resume_version(session, user, payload.resume_version_id)
        text = record.payload['text'] if payload.text is None else payload.text
        category = payload.category or record.payload['category']
        candidates = record.payload.get('ai_fields', []) if category == record.payload['category'] else []
        return materials.compare_with_resume(text, category, version, candidates)
    @app.post('/api/v1/materials/{material_id}/autofill')
    def autofill_material(material_id: UUID, payload: MaterialAutofill, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, material_id, 'material')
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
        return material_data(record)
    @app.patch('/api/v1/materials/{material_id}')
    def confirm_material(material_id: UUID, payload: MaterialText, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, material_id, 'material')
        if record.revision != payload.revision:
            raise HTTPException(409, '材料已更新，请刷新后再试')
        updated = {**record.payload, 'name': payload.name, 'text': payload.text, 'category': payload.category, 'status': 'confirmed', 'parse_error': None, 'updated_at': now()}
        if payload.text != record.payload['text'] or payload.category != record.payload['category']:
            updated['ai_status'] = None
            candidates = record.payload.get('ai_fields', []) if payload.category == record.payload['category'] else []
            updated['ai_fields'] = materials.grounded_supplements(payload.text, payload.category, candidates, materials.fields(payload.text))
        if 'resume_version_id' in payload.model_fields_set:
            if payload.resume_version_id is not None:
                version = material_resume_version(session, user, payload.resume_version_id)
                updated['resume_version_id'] = version['id']
            else:
                updated.pop('resume_version_id', None)
        record.payload = updated
        session.flush()
        return material_data(record)
    @app.post('/api/v1/materials/{material_id}/reparse')
    def reparse_material(material_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, material_id, 'material')
        if record.payload['status'] == 'confirmed':
            raise HTTPException(409, '已确认材料不重新解析，请直接修改或上传新材料')
        key = record.payload['file_key']
        result = extract_material(storage.read(key), Path(key).suffix, record.payload['category'])
        record.payload = {**record.payload, **result, 'updated_at': now()}
        session.flush()
        return material_data(record)
    @app.get('/api/v1/materials/{material_id}/file')
    def material_file(material_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, material_id, 'material')
        return storage.response(record.payload['file_key'], record.payload['filename'])
    @app.delete('/api/v1/materials/{material_id}', status_code=204)
    def delete_material(material_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, material_id, 'material')
        storage.delete(record.payload['file_key'])
        session.delete(record)
    def job_payload(payload, revision):
        data = payload.model_dump(exclude={'revision', 'confirmed'})
        reqs = data['requirements'] if data['requirements'] is not None else documents.requirements(payload.description)
        if not payload.title.strip() or not payload.description.strip() or not reqs:
            raise HTTPException(422, '岗位名称、描述和至少一项要求不能为空')
        for req in reqs:
            if not req['label'].strip() or not req['source'].strip() or req['source'] not in payload.description:
                raise HTTPException(422, '每项要求必须引用 JD 中的连续原文')
        return job_matching.prepare_job({**data, 'requirements': reqs, 'revision': revision, 'status': 'confirmed' if payload.confirmed else 'needs_confirmation'})
    @app.get('/api/v1/jobs')
    def list_jobs(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return [j.payload for j in collection(session, user, 'job')]
    @app.post('/api/v1/jobs', status_code=201)
    def add_job(payload: JobInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return put(session, user, 'job', job_payload(payload, 1)).payload
    @app.patch('/api/v1/jobs/{job_id}')
    def edit_job(job_id: UUID, payload: JobInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, job_id, 'job')
        if payload.revision != record.payload['revision']:
            raise HTTPException(409, '岗位已更新，请刷新后再保存')
        if record.payload.get('description_warning') and payload.description == record.payload['description'] and payload.confirmed:
            raise HTTPException(409, '来源 JD 尚未核实，请补全或修正岗位描述后再确认')
        warning = record.payload.get('description_warning', '') if payload.description == record.payload['description'] else ''
        previous = record.payload
        data = {**previous, **job_payload(payload, previous['revision'] + 1), 'description_warning': warning}
        record.payload = job_matching.prepare_job(data, previous)
        return record.payload
    @app.delete('/api/v1/jobs/{job_id}', status_code=204)
    def delete_job(job_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, job_id, 'job')
        remove_related(session, user, list(session.scalars(select(Resource).where(Resource.owner_id == user.id))), {record.id})
    @app.get('/api/v1/admin/jobs')
    def admin_jobs(status: Literal['needs_review', 'published', 'inactive'] | None = None,
                   keyword: str = Query('', max_length=120), page: int | None = Query(None, ge=1),
                   page_size: int = Query(25, ge=1, le=100), user=Depends(require_admin), session=Depends(db, scope='function')):
        query = select(SharedJob)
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
    @app.post('/api/v1/admin/jobs', status_code=201)
    def admin_create_job(payload: AdminJobInput, user=Depends(require_admin), session=Depends(db, scope='function')):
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
        if os.getenv('JOB_CATALOGUE_NAME'):
            data['database_name'] = os.getenv('JOB_CATALOGUE_NAME')
        data.update({'id': job_id, 'source': 'admin', 'source_key': f'admin:{job_id}', 'source_job_id': '', 'published_at': '', 'collected_at': stamp, 'last_checked_at': stamp, 'active': payload.status != 'inactive', 'requirements': documents.requirements(description), 'description_quality': 'plain', 'admin_edited': True, 'revision': 1})
        try:
            data = job_matching.prepare_job(data, supplied=payload.matching_profile)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        row = SharedJob(id=job_id, source_key=data['source_key'], created_at=stamp, updated_at=stamp, payload=data)
        session.add(row)
        audit(session, user, 'job.create', job_id, after=data)
        return data
    @app.patch('/api/v1/admin/jobs/{job_id}')
    def admin_edit_job(job_id: UUID, payload: AdminJobInput, user=Depends(require_admin), session=Depends(db, scope='function')):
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
    @app.post('/api/v1/admin/zzu/sync', status_code=202)
    def start_zzu_sync(background_tasks: BackgroundTasks, limit_per_category: int = 5, user=Depends(require_admin), session=Depends(db, scope='function')):
        if not 1 <= limit_per_category <= 20:
            raise HTTPException(422, '每类岗位采集数量须在 1 到 20 之间')
        run = JobSyncRun(id=identifier(), initiated_by=user.id, status='queued', started_at=now(), completed_at=None, result={})
        session.add(run)
        session.flush()
        background_tasks.add_task(sync_zzu, run.id, app.state.sessions, limit_per_category)
        return {'id': run.id, 'status': run.status, 'limit_per_category': limit_per_category}
    @app.get('/api/v1/admin/sync-runs')
    def sync_runs(user=Depends(require_admin), session=Depends(db, scope='function')):
        return [{'id': run.id, 'status': run.status, 'started_at': run.started_at, 'completed_at': run.completed_at, 'result': run.result} for run in session.scalars(select(JobSyncRun).order_by(JobSyncRun.started_at.desc()).limit(20))]
    @app.get('/api/v1/admin/sync-runs/{run_id}')
    def sync_run(run_id: UUID, user=Depends(require_admin), session=Depends(db, scope='function')):
        run = session.get(JobSyncRun, str(run_id))
        if run is None:
            raise HTTPException(404, '同步记录不存在')
        return {'id': run.id, 'status': run.status, 'started_at': run.started_at, 'completed_at': run.completed_at, 'result': run.result}
    @app.get('/api/v1/job-expectations')
    def expectations(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        rows = session.scalars(select(JobExpectation).where(JobExpectation.owner_id == user.id).order_by(JobExpectation.created_at, JobExpectation.id))
        return [expectation_data(row) for row in rows]
    @app.post('/api/v1/job-expectations', status_code=201)
    def add_expectation(payload: ExpectationInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        lock_expectations(session, user)
        for slot in range(1, 6):
            row = JobExpectation(id=identifier(), owner_id=user.id, slot=slot, filters=payload.filters.model_dump(mode='json'))
            try:
                with session.begin_nested():
                    session.add(row)
                    session.flush()
                return expectation_data(row)
            except IntegrityError:
                continue
        raise HTTPException(409, '最多保存五个求职期望，请先删除已有期望')
    @app.put('/api/v1/job-expectations')
    def save_expectation_set(payload: ExpectationSet, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        lock_expectations(session, user)
        key = str(payload.request_id)
        request = payload.model_dump(mode='json')
        previous = session.scalar(select(Resource).where(Resource.owner_id == user.id, Resource.kind == 'expectation_save', Resource.source_key == key))
        if previous:
            if previous.payload['request'] != request:
                raise HTTPException(409, '请勿重复使用不同内容的保存请求')
            return previous.payload['items']
        saved = apply_expectation_set(payload, user, session)
        receipt = put(session, user, 'expectation_save', {'request': request, 'items': saved})
        receipt.source_key = key
        return saved
    def apply_expectation_set(payload, user, session):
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
        saved = [expectation_data(row) for row in session.scalars(select(JobExpectation).where(JobExpectation.owner_id == user.id).order_by(JobExpectation.created_at, JobExpectation.id))]
        return saved
    @app.patch('/api/v1/job-expectations/{expectation_id}')
    def edit_expectation(expectation_id: UUID, payload: ExpectationInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        lock_expectations(session, user)
        row = expectation_row(session, user, expectation_id)
        if payload.revision != row.revision:
            raise HTTPException(409, '求职期望已更新，请重新打开后修改')
        row.filters = payload.filters.model_dump(mode='json')
        row.updated_at = now()
        session.flush()
        return expectation_data(row)
    @app.delete('/api/v1/job-expectations/{expectation_id}', status_code=204)
    def delete_expectation(expectation_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        lock_expectations(session, user)
        session.delete(expectation_row(session, user, expectation_id))
    @app.get('/api/v1/public/jobs')
    def public_jobs(keyword: str = Query(default='', max_length=200), page: int = Query(default=1, ge=1), session=Depends(db, scope='function')):
        # Public catalogue never resolves personal expectations or resume data.
        fields = ('title', 'company', 'location', 'salary', 'category', 'description', 'education', 'major', 'industry', 'job_function', 'experience', 'source', 'source_url', 'published_at', 'last_checked_at', 'description_quality', 'card_summary')
        visible = []
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() == 'true':
            for row in session.scalars(select(SharedJob).order_by(SharedJob.updated_at.desc(), SharedJob.id)):
                job = row.payload
                if catalogue_visible(job) and (not keyword.strip() or keyword.strip().casefold() in ' '.join(str(job.get(key) or '') for key in ('title', 'company', 'description')).casefold()):
                    visible.append({'id': row.id, **{key: job.get(key) for key in fields}})
        visible.sort(key=job_filters.card_content_priority, reverse=True)
        return {'items': visible[(page - 1) * 12:page * 12], 'total': len(visible), 'page': page}

    @app.get('/api/v1/shared-jobs')
    def shared_jobs(criteria: Annotated[JobFilters, Query()], user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        groups, _ = filter_groups(session, user, criteria)
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() != 'true':
            return []
        rows = session.scalars(select(SharedJob).order_by(SharedJob.updated_at.desc()))
        jobs = [{**row.payload, 'id': row.id} for row in rows if catalogue_visible(row.payload) and any(job_filters.meets_constraints(row.payload, group) for group in groups)]
        return sorted(jobs, key=job_filters.card_content_priority, reverse=True)
    @app.get('/api/v1/shared-jobs/options')
    def shared_job_options(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        counts = {key: Counter() for key in ('locations', 'positions', 'industries', 'job_functions', 'majors')}
        role_counts = Counter()
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() == 'true':
            for row in session.scalars(select(SharedJob)):
                job = row.payload
                if not catalogue_visible(job):
                    continue
                role_counts.update(job_roles.role_ids(job))
                counts['locations'].update(job_filters.city_options(job.get('location')))
                counts['majors'].update(job_filters.major_options(job.get('major')))
                for field, source in [('positions', 'title'), ('industries', 'industry'), ('job_functions', 'job_function')]:
                    value = (job.get(source) or '').strip()
                    if value and value not in {'/', '-'} and len(value) <= 200:
                        counts[field][value] += 1
        return {**{field: [{'value': value, 'count': count} for value, count in sorted(counter.items(), key=lambda item: (-item[1], item[0]))] for field, counter in counts.items()}, 'roles': job_roles.catalogue(role_counts)}
    @app.get('/api/v1/shared-jobs/{job_id}')
    def shared_job(job_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() != 'true':
            raise HTTPException(404, '岗位不存在')
        row = session.get(SharedJob, str(job_id))
        if row is None or not catalogue_visible(row.payload):
            raise HTTPException(404, '岗位不存在')
        return {**row.payload, 'id': row.id}
    @app.post('/api/v1/shared-jobs/{job_id}/target', status_code=201)
    def source_target(job_id: UUID, response: Response, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        source = shared_job(job_id, user, session)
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
    @app.post('/api/v1/recommendations', status_code=201)
    def recommend(payload: RecommendationInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() != 'true':
            raise HTTPException(503, '共享岗位推荐暂未开放')
        version = resource(session, user, payload.resume_version_id, 'version').payload
        if version['status'] != 'confirmed':
            raise HTTPException(409, '请先确认简历版本')
        groups, expectation_groups = filter_groups(session, user, payload)
        rows = session.scalars(select(SharedJob).order_by(SharedJob.updated_at.desc()))
        ranked = []
        excluded_count = 0
        for row in rows:
            job = row.payload
            if not catalogue_visible(job):
                continue
            if job.get('description_quality') in {'missing', 'obfuscated', 'needs_review'}:
                excluded_count += 1
                continue
            if not any(job_filters.meets_constraints(job, group) for group in groups):
                excluded_count += 1
                continue
            requirements = job.get('requirements') or documents.requirements(job.get('description', ''))
            if not requirements:
                continue
            job = {**job, 'id': row.id}
            analysis_job = {**job, 'requirements': requirements}
            items = analysis.match_items(version, analysis_job, 'rules')
            score, dimensions, coverage = analysis.scores(items)
            ranked.append({'job': job, 'priority_score': score, 'coverage': coverage, 'dimensions': dimensions, 'items': items, 'priority': '优先关注' if score >= 50 else ('可以尝试' if score > 0 else '补充信息后再判断')})
        ranked.sort(key=lambda item: (item['priority_score'], item['coverage'], item['job'].get('published_at', '')), reverse=True)
        criteria = groups[0].model_dump(mode='json') if not expectation_groups else {'keyword': payload.keyword, 'expectation_ids': [row['id'] for row in expectation_groups], 'expectation_groups': expectation_groups}
        criteria['resume_version_id'] = str(payload.resume_version_id)
        snapshot = {'resume_version_id': version['id'], 'resume_snapshot': version, 'criteria': criteria, 'jobs': ranked, 'excluded_count': excluded_count, 'engine': 'literal-evidence-ranking-v1', 'note': '仅将已选择的条件作为限制，未选条件不限；筛选后按已确认简历中的字面证据排序，不代表录用概率；“信息不足”表示简历未提供证据。'}
        record = put(session, user, 'recommendation', snapshot)
        return record.payload
    def matching_resume(session, user, version_id):
        record = resource(session, user, version_id, 'version')
        if record.payload.get('status') != 'confirmed' or not record.payload.get('text', '').strip():
            raise HTTPException(409, '请选择已保存的简历')
        siblings = collection(session, user, 'version', record.parent_id)
        latest = max((r for r in siblings if r.payload.get('status') != 'parse_failed'), key=lambda r: r.payload.get('number', 0), default=record)
        if latest.id != record.id:
            raise HTTPException(409, '请选择当前已保存的简历')
        return record.payload
    def execute_recommendations(payload, user, session, progress=None):
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() != 'true':
            raise HTTPException(503, '共享岗位推荐暂未开放')
        version = matching_resume(session, user, payload.resume_version_id)
        groups, expectation_groups = filter_groups(session, user, payload)
        criteria = {**payload.model_dump(mode='json'), 'expectation_groups': expectation_groups}
        snapshot_key = job_matching.snapshot_key(session, version, user.id,
            {**criteria, 'resolved_groups': [group.model_dump(mode='json') for group in groups]})
        previous = job_matching.cached(session, snapshot_key)
        if previous:
            record = session.get(Resource, previous['result_id'])
            if record is not None and record.owner_id == user.id and record.kind == 'job_matching':
                ids = [item['job']['id'] for item in record.payload['jobs']]
                current = {row.id: row.payload for row in session.scalars(select(SharedJob).where(SharedJob.id.in_(ids)))} if ids else {}
                return {**record.payload, 'jobs': [{**item, 'job': {**current[item['job']['id']], 'id': item['job']['id']}} for item in record.payload['jobs']]}
        jobs = [{**row.payload, 'id': row.id} for row in session.scalars(select(SharedJob)) if catalogue_visible(row.payload) and row.payload.get('description_quality') not in {'missing', 'obfuscated', 'needs_review'} and any(job_filters.meets_constraints(row.payload, group) for group in groups)]
        cache_key = job_matching.recommendation_key(jobs, version, user.id, {**payload.model_dump(mode='json'), 'expectation_groups': expectation_groups})
        saved = job_matching.cached(session, cache_key)
        ranked = saved['jobs'] if saved is not None else []
        if saved is not None:
            current_jobs = {job['id']: job for job in jobs}
            ranked = [{**item, 'job': current_jobs[item['job']['id']]} for item in ranked]
        if saved is None:
            if jobs:
                candidates = job_matching.candidates(session, jobs, version, user.id)
                # Persist shared vectors independently of private scoring, avoiding
                # rebuilding an otherwise successful index after model failure.
                session.commit()
                initial = min(len(candidates), max(50, min(200, int(os.getenv('MATCH_CANDIDATE_COUNT', '80')))))
                # Expand recall only when conflicts / unreadable requirements reduce
                # successful eligible results below fifty.
                cursor = 0
                while cursor < len(candidates) and len(ranked) < 50:
                    end = initial if cursor == 0 else min(cursor + 50, len(candidates))
                    batch = job_matching.rerank(candidates[cursor:end], version['text'])
                    def publish(items):
                        combined = sorted(ranked + items, key=lambda item: (-item['priority_score'], -item['coverage'], item['job']['id']))[:50]
                        progress({'id': '', 'jobs': combined, 'criteria': {**payload.model_dump(mode='json')}, 'engine': job_matching.VERSION, 'note': '', 'resume_name': version.get('name', ''), 'resume_version_id': version['id']})
                    ranked.extend(job_matching.match_many(session, batch, version, user.id, **({'progress': publish} if progress else {})))
                    cursor = end
            ranked.sort(key=lambda item: (-item['priority_score'], -item['coverage'], item['job']['id']))
            job_matching.store(session, cache_key, 'recommendation', {'jobs': ranked}, user.id)
        snapshot = {'resume_version_id': version['id'], 'resume_name': version.get('name', ''), 'resume_snapshot': version, 'criteria': {**payload.model_dump(mode='json'), 'expectation_groups': expectation_groups}, 'jobs': ranked[:50], 'excluded_count': len(jobs) - len(ranked), 'engine': job_matching.VERSION, 'note': ''}
        result = put(session, user, 'job_matching', snapshot).payload
        job_matching.store(session, snapshot_key, 'recommendation_snapshot', {'result_id': result['id']}, user.id)
        return result
    @app.post('/api/v1/job-matching/recommendations', status_code=201)
    def matching_recommendations(payload: RecommendationInput, request: Request, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        if 'application/x-ndjson' not in request.headers.get('accept', ''):
            return execute_recommendations(payload, user, session)
        # Validate ownership before opening a successful HTTP stream. The worker
        # owns its transaction; request-scoped sessions close before streaming.
        matching_resume(session, user, payload.resume_version_id)
        filter_groups(session, user, payload)
        owner = user.id
        events = Queue()
        stopped = Event()
        def publish(value):
            if stopped.is_set():
                raise RuntimeError('matching cancelled')
            events.put({'type': 'progress', 'result': value})
        def work():
            try:
                with sessions() as worker:
                    result = execute_recommendations(payload, worker.get(User, owner), worker, publish)
                    if stopped.is_set():
                        raise RuntimeError('matching cancelled')
                    worker.commit()
                events.put({'type': 'complete', 'result': result})
            except HTTPException as exc:
                events.put({'detail': exc.detail})
            except Exception:
                events.put({'detail': '匹配未完成，请重试'})
            finally:
                events.put(None)
        def stream():
            Thread(target=work, daemon=True).start()
            try:
                while True:
                    event = events.get()
                    if event is None:
                        break
                    yield json.dumps(event, ensure_ascii=False) + '\n'
            finally:
                stopped.set()
        return StreamingResponse(stream(), media_type='application/x-ndjson', headers={'X-Accel-Buffering': 'no', 'Cache-Control': 'no-store'})
    @app.get('/api/v1/job-matching/{result_id}/jobs/{job_id}')
    def matching_detail(result_id: UUID, job_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        result = resource(session, user, result_id, 'job_matching').payload
        item = next((item for item in result['jobs'] if item['job']['id'] == str(job_id)), None)
        if item is None:
            raise HTTPException(404, '匹配结果不存在')
        return {**item, 'resume_name': result['resume_name'], 'resume_version_id': result['resume_version_id'], 'engine': result['engine']}
    @app.post('/api/v1/job-matching/targets', status_code=201)
    def matching_target(payload: MatchInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        version = matching_resume(session, user, payload.resume_version_id)
        target = resource(session, user, payload.job_id, 'job').payload
        job = {**target.get('source_snapshot', {}), **target, 'id': str(payload.job_id)}
        if not job.get('description', '').strip() or target.get('description_warning'):
            raise HTTPException(409, '岗位JD缺失或异常，暂无法匹配')
        item = job_matching.match_many(session, [job], version, user.id, single=True)[0]
        result = put(session, user, 'job_matching', {'resume_version_id': version['id'], 'resume_name': version.get('name', ''), 'jobs': [item], 'engine': job_matching.VERSION})
        return {**item, 'resume_name': version.get('name', ''), 'resume_version_id': version['id'], 'engine': job_matching.VERSION, 'result_id': result.id}
    @app.get('/api/v1/recommendations')
    def recommendations(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return [row.payload for row in collection(session, user, 'recommendation')]
    @app.get('/api/v1/recommendations/{recommendation_id}')
    def recommendation(recommendation_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return resource(session, user, recommendation_id, 'recommendation').payload
    @app.post('/api/v1/matches', status_code=201)
    def match(payload: MatchInput, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        version, job = confirmed_inputs(session, user, payload)
        model_config = llm.resolve() if payload.mode == 'model' else None
        items = analysis.match_items(version, job, payload.mode, model_config)
        score, dimensions, coverage = analysis.scores(items)
        result = {'resume_version_id': version['id'], 'job_id': job['id'], 'resume_snapshot': version, 'job_snapshot': job, 'score': score, 'dimensions': dimensions, 'coverage': coverage, 'items': items, **analysis.metadata(payload.mode, model_config)}
        result['diagnosis'] = analysis.diagnosis({**result, 'id': ''}, model_config)
        record = put(session, user, 'report', result)
        record.payload = {**record.payload, 'diagnosis': {**result['diagnosis'], 'report_id': record.id}}
        return record.payload
    @app.get('/api/v1/reports')
    def reports(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return [r.payload for r in collection(session, user, 'report')]
    @app.get('/api/v1/matches/{report_id}')
    def report(report_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return resource(session, user, report_id, 'report').payload
    @app.post('/api/v1/diagnoses')
    def diagnose(report_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return resource(session, user, report_id, 'report').payload['diagnosis']
    @app.get('/api/v1/reports/{report_id}/export')
    def export_report(report_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        data = resource(session, user, report_id, 'report').payload
        return JSONResponse(data, headers={'Content-Disposition': f'attachment; filename="career-report-{report_id}.json"'})
    @app.post('/api/v1/interviews', status_code=201)
    def start_interview(payload: InterviewStart, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        if payload.interaction == 'voice':
            speech.resolve()
        version, job = interview_inputs(session, user, payload)
        model_config = llm.resolve() if payload.mode == 'model' else None
        if payload.mode == 'model':
            policy = interview_v2.prepare(job, version, payload.target_minutes, model_config)
            first = policy['question_snapshots'][0]
            record = put(session, user, 'interview', {
                'resume_version_id': version['id'], 'job_id': job['id'], 'resume_snapshot': version, 'job_snapshot': job,
                'interview_version': adaptive_interview.INTERVIEW_VERSION, 'status': 'active', 'question_index': 0,
                'questions': [first['question']], 'topics': [first['topic']], 'modules': [first['module']],
                'turns': [], 'target_minutes': payload.target_minutes, 'elapsed_seconds': 0, 'summary': None,
                'interaction': payload.interaction, **analysis.metadata(payload.mode, model_config), **policy,
                'bank_snapshots': interview_questions.matching(session, job),
            })
            return interview_v2.public(record.payload)
        return put(session, user, 'interview', {'resume_version_id': version['id'], 'job_id': job['id'], 'resume_snapshot': version, 'job_snapshot': job, 'status': 'active', 'question_index': 0, 'questions': analysis.questions(job, version, payload.mode, model_config), 'turns': [], 'followup_used': False, **analysis.metadata(payload.mode, model_config)}).payload
    def interview_view(payload):
        if interview_v2.enabled(payload):
            return interview_v2.public(payload)
        if payload.get('interaction') == 'voice':
            return voice_interview.view(payload)
        if payload.get('interview_version') == adaptive_interview.INTERVIEW_VERSION and payload['status'] == 'active':
            return {**payload, 'turns': [{'question': turn['question'], 'answer': turn['answer']} for turn in payload['turns']]}
        return payload
    @app.get('/api/v1/interviews')
    def list_interviews(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return [interview_view(r.payload) for r in collection(session, user, 'interview')]
    @app.get('/api/v1/interviews/{interview_id}')
    def interview(interview_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return interview_view(resource(session, user, interview_id, 'interview').payload)
    @app.get('/api/v1/interviews/{interview_id}/review')
    def review_interview(interview_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        current = resource(session, user, interview_id, 'interview').payload
        if interview_v2.enabled(current):
            return interview_v2.public(current, review=True)
        turns = [{**turn} for turn in current['turns']]
        for turn in turns:
            if turn.get('assessment_status') not in (None, 'done'):
                turn.pop('feedback', None)
        result = {**current, 'turns': turns}
        if current['status'] != 'completed':
            assessed = [turn for turn in turns if turn.get('feedback')]
            weight = sum(turn.get('weight', 1) for turn in assessed)
            score = round(sum(turn['feedback']['score'] * turn.get('weight', 1) for turn in assessed) / weight) if weight else None
            result['summary'] = {
                'average': score, 'grade': adaptive_interview.grade(score) if score is not None else '未评价',
                'suggestions': list(dict.fromkeys(turn['feedback']['suggestion'] for turn in assessed if turn['feedback'].get('suggestion'))),
                'scoring_note': '阶段性评分仅汇总已提交且已评估的回答，未考察内容不计分。',
            }
        return result
    @app.delete('/api/v1/interviews/{interview_id}', status_code=204)
    def delete_interview(interview_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, interview_id, 'interview')
        session.execute(delete(VoiceSubmission).where(VoiceSubmission.interview_id == str(interview_id)))
        session.execute(delete(VoiceSession).where(VoiceSession.interview_id == str(interview_id)))
        session.delete(record)
    @app.post('/api/v1/interviews/{interview_id}/answers')
    def submit(interview_id: UUID, payload: Answer, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, interview_id, 'interview')
        current = record.payload
        if current.get('interaction') == 'voice':
            raise HTTPException(409, '请使用语音会话的回答结束按钮提交。')
        if current['status'] != 'active' or current['question_index'] != payload.question_index:
            raise HTTPException(409, '当前问题已处理，请刷新会话')
        if not payload.answer.strip():
            raise HTTPException(422, '回答不能为空')
        if interview_v2.enabled(current):
            if current.get('pending_question') or current['question_index'] >= len(current['questions']):
                raise HTTPException(409, '请等待下一题准备完成')
            index = current['question_index']
            question = current['question_snapshots'][index]
            turn = {'id': str(uuid4()), 'question': question['question'], 'module': question['module'],
                    'topic': question['topic'], 'kind': question.get('kind', 'question'),
                    'answer': payload.answer.strip(), 'assessment_status': 'pending', 'revision': 1, 'weight': 1}
            record.payload = {**current, 'turns': current['turns'] + [turn], 'question_index': index + 1,
                              'pending_question': True, 'elapsed_seconds': current['elapsed_seconds'] + payload.active_seconds}
            try:
                session.commit()
            except StaleDataError:
                session.rollback()
                raise HTTPException(409, '当前问题已提交，请刷新会话') from None
            return interview_view(record.payload)
        q = current['questions'][current['question_index']]
        model_config = llm.resolve({'provider': current.get('provider', 'ollama'), 'model': current.get('model')}) if current['engine'] == 'model' else None
        if current.get('interview_version') == adaptive_interview.INTERVIEW_VERSION:
            topic = current['topics'][current['question_index']]
            module = (current.get('modules') or ['未分类'] * len(current['questions']))[current['question_index']]
            result = adaptive_interview.assess(payload.answer, q, topic, current['job_snapshot'], current['resume_snapshot'], model_config)
            consecutive_low = adaptive_interview.repeated_low(current['turns'], topic, result['score'])
            turns = current['turns'] + [{'question': q, 'module': module, 'topic': topic, 'answer': payload.answer, 'feedback': result,
                                         'weight': 1.5 if consecutive_low else 1}]
            elapsed = round(current['elapsed_seconds'] + payload.active_seconds, 1)
            remaining = current['target_minutes'] * 60 - elapsed
            next_step = adaptive_interview.question(
                current['job_snapshot'], current['resume_snapshot'], turns, remaining, model_config, consecutive_low)
            completed = next_step.action == 'finish'
            questions, topics, modules = list(current['questions']), list(current['topics']), list(current.get('modules', []))
            if not completed:
                questions.append(next_step.question)
                topics.append(next_step.topic)
                modules.append(next_step.module)
            summary = adaptive_interview.summary(turns, current['job_snapshot'], current['resume_snapshot'], model_config, False) if completed else None
            record.payload = {**current, 'questions': questions, 'topics': topics, 'modules': modules, 'turns': turns,
                              'question_index': current['question_index'] + 1, 'elapsed_seconds': elapsed,
                              'status': 'completed' if completed else 'active', 'summary': summary}
            session.flush()
            return interview_view(record.payload)
        result = analysis.feedback(payload.answer, q, current['engine'], model_config)
        questions = list(current['questions'])
        followed = current['followup_used']
        # One adaptive clarification at most, bounded to four total questions.
        if not followed and result['score'] < 60:
            questions.insert(current['question_index'] + 1, result['followup'])
            followed = True
        turns = current['turns'] + [{'question': q, 'answer': payload.answer, 'feedback': result}]
        index = current['question_index'] + 1
        status = 'completed' if index >= len(questions) else 'active'
        summary = None
        if status == 'completed':
            summary = {'average': round(sum(t['feedback']['score'] for t in turns) / len(turns)), 'suggestions': list(dict.fromkeys(t['feedback']['suggestion'] for t in turns))}
        record.payload = {**current, 'questions': questions, 'turns': turns, 'question_index': index, 'status': status, 'followup_used': followed, 'summary': summary}
        session.flush()
        return interview_view(record.payload)
    @app.post('/api/v1/interviews/{interview_id}/finish')
    def finish_interview(interview_id: UUID, payload: InterviewFinish, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, interview_id, 'interview')
        current = record.payload
        if current.get('interaction') == 'voice':
            raise HTTPException(409, '请在语音会话内结束面试。')
        if current.get('interview_version') != adaptive_interview.INTERVIEW_VERSION or current['status'] != 'active' or current['question_index'] != payload.question_index:
            raise HTTPException(409, '当前面试已更新，请刷新会话')
        if interview_v2.enabled(current):
            record.payload = {**current, 'status': 'reviewing', 'pending_finish': True, 'pending_question': False, 'early_end': True,
                              'elapsed_seconds': current['elapsed_seconds'] + payload.active_seconds}
            session.commit()
            return interview_view(record.payload)
        elapsed = round(current['elapsed_seconds'] + payload.active_seconds, 1)
        config = llm.resolve({'provider': current['provider'], 'model': current['model']}) if current['turns'] else None
        review = adaptive_interview.summary(current['turns'], current['job_snapshot'], current['resume_snapshot'], config,
                                            elapsed < current['target_minutes'] * 60)
        record.payload = {**current, 'status': 'completed', 'elapsed_seconds': elapsed, 'summary': review}
        session.flush()
        return interview_view(record.payload)
    @app.post('/api/v1/interviews/{interview_id}/extend')
    def extend_interview(interview_id: UUID, payload: InterviewExtend, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, interview_id, 'interview')
        current = record.payload
        if current.get('interaction') == 'voice':
            raise HTTPException(409, '请在语音会话内延长面试。')
        if current.get('interview_version') != adaptive_interview.INTERVIEW_VERSION or current['status'] != 'active' or current['question_index'] != payload.question_index:
            raise HTTPException(409, '当前面试已更新，请刷新会话')
        record.payload = {**current, 'target_minutes': min(180, current['target_minutes'] + payload.minutes),
                          'elapsed_seconds': round(current['elapsed_seconds'] + payload.active_seconds, 1)}
        session.flush()
        return interview_view(record.payload)
    @app.get('/api/v1/interviews/{interview_id}/export')
    def export_interview(interview_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        return JSONResponse(interview_view(resource(session, user, interview_id, 'interview').payload), headers={'Content-Disposition': f'attachment; filename="interview-{interview_id}.json"'})
    @app.delete('/api/v1/auth/account', status_code=204)
    def delete_account(user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        for r in collection(session, user, 'resume') + collection(session, user, 'material'):
            if r.payload.get('file_key'):
                storage.delete(r.payload['file_key'])
        session.execute(delete(VoiceSubmission).where(VoiceSubmission.interview_id.in_(select(VoiceSession.interview_id).where(VoiceSession.owner_id == user.id))))
        session.execute(delete(VoiceSession).where(VoiceSession.owner_id == user.id))
        session.execute(delete(JobExpectation).where(JobExpectation.owner_id == user.id))
        session.execute(delete(Resource).where(Resource.owner_id == user.id))
        session.execute(delete(LoginSession).where(LoginSession.owner_id == user.id))
        session.execute(delete(MatchingArtifact).where(MatchingArtifact.owner_id == user.id))
        session.delete(user)
    @app.post('/api/v1/interviews/{interview_id}/retry')
    def retry_interview(interview_id: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = resource(session, user, interview_id, 'interview')
        if not interview_v2.enabled(record.payload) or record.payload['status'] == 'completed':
            raise HTTPException(409, '当前面试无需重试')
        data = dict(record.payload)
        data.pop('voice_error', None)
        data.pop('voice_error_code', None)
        data.pop('voice_error_message', None)
        record.payload = data
        session.flush()
        return interview_view(data)
    interview_questions.install(app, require_admin, db)
    admin_workspace.install(app, require_admin, db, password_hash, admin_edit_job, AdminJobInput)
    question_imports.install(app, require_admin, db)
    voice_interview.install(app, current_user, db)
    return app

app = create_app()
