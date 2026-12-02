"""Versioned internal question catalogue. Models have no direct database access."""
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy import update as sql_update

from app.core.database import now
from app.modules.administration.audit import audit
from app.modules.interviews.engine import rubric
from app.modules.interviews.models import InterviewQuestion, QuestionCatalogueLock


class QuestionInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question: str = Field(min_length=1, max_length=500)
    module: Literal['岗位专业能力', '行为与通用能力']
    indicator_ids: list[str] = Field(min_length=1, max_length=5)
    job_keywords: list[str] = Field(default_factory=list, max_length=30)
    reference_answer: str = Field(min_length=1, max_length=3000)
    reference_points: list[str] = Field(min_length=1, max_length=10)
    anchors: list[str] = Field(min_length=5, max_length=5)
    version: int | None = Field(default=None, ge=1)
    enabled: bool = True
    knowledge_points: list[str] = Field(default_factory=list, max_length=30)

    @model_validator(mode='after')
    def validate_fields(self):
        keys = {i['id'] for i in rubric() if i['module'] == self.module}
        if not set(self.indicator_ids) <= keys or len(set(self.indicator_ids)) != len(self.indicator_ids):
            raise ValueError('指标必须属于指定模块且不能重复')
        if any(not s.strip() for s in [self.question, self.reference_answer, *self.reference_points, *self.anchors, *self.job_keywords]):
            raise ValueError('题目与参考内容不能只含空白')
        if any(not s.strip() or len(s) > 200 for s in self.knowledge_points + self.job_keywords):
            raise ValueError('知识点和岗位方向须为1到200字')
        if any(len(s) > 2000 for s in self.reference_points + self.anchors):
            raise ValueError('参考要点和评分标准每项不得超过2000字')
        return self


def snapshot(row):
    return {**row.payload, 'id': row.id, 'version': row.revision,
            'created_at': row.created_at, 'updated_at': row.updated_at}


def matching(session, job):
    # Snapshot candidates once; later catalogue edits never change a running interview.
    text = (job.get('title', '') + ' ' + job.get('description', '')).casefold()
    return [snapshot(row) for row in session.scalars(select(InterviewQuestion).order_by(InterviewQuestion.created_at, InterviewQuestion.id))
            if row.payload.get('enabled', True) and (not row.payload['job_keywords'] or any(k.casefold() in text for k in row.payload['job_keywords']))]


def initialize_lock(sessions):
    from sqlalchemy.exc import IntegrityError
    try:
        with sessions.begin() as session:
            if not session.get(QuestionCatalogueLock, 1):
                session.add(QuestionCatalogueLock(id=1, value=0))
    except IntegrityError:
        pass  # Another application process initialized the same singleton.


def lock_catalogue(session):
    session.execute(sql_update(QuestionCatalogueLock).where(QuestionCatalogueLock.id == 1).values(value=0))


def normalized(value):
    import re
    import unicodedata
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', value)).casefold()


def install(app, admin_user, db):
    @app.get('/api/v1/admin/interview-questions')
    def listing(keyword: str = Query('', max_length=120), module: str = '', enabled: bool | None = None,
                page: int | None = Query(None, ge=1), page_size: int = Query(25, ge=1, le=100),
                user=Depends(admin_user, scope='function'), session=Depends(db, scope='function')):
        query = select(InterviewQuestion)
        if keyword.strip():
            matches = [InterviewQuestion.payload['question'].as_string().icontains(keyword.strip(), autoescape=True)]
            for key in ('job_keywords', 'knowledge_points'):
                # Search decoded values, not JSON-escaped array text (notably Chinese on SQLite).
                expand = func.json_each if session.bind.dialect.name == 'sqlite' else func.json_array_elements_text
                values = expand(InterviewQuestion.payload[key]).table_valued('value').alias('search_' + key)
                matches.append(select(1).select_from(values).where(values.c.value.icontains(keyword.strip(), autoescape=True)).exists())
            query = query.where(or_(*matches))
        if module:
            query = query.where(InterviewQuestion.payload['module'].as_string() == module)
        if enabled is not None:
            value = InterviewQuestion.payload['enabled'].as_boolean()
            query = query.where(or_(value == True, value.is_(None)) if enabled else value == False)
        total = session.scalar(select(func.count()).select_from(query.subquery())) if page else 0
        query = query.order_by(InterviewQuestion.updated_at.desc(), InterviewQuestion.id)
        if page:
            query = query.offset((page - 1) * page_size).limit(page_size)
        items = [snapshot(row) for row in session.scalars(query)]
        return {'items': items, 'total': total} if page else items

    @app.post('/api/v1/admin/interview-questions', status_code=201)
    def create(payload: QuestionInput, user=Depends(admin_user, scope='function'), session=Depends(db, scope='function')):
        lock_catalogue(session)
        row = InterviewQuestion(id=str(uuid4()), payload=payload.model_dump(exclude={'version'}))
        session.add(row)
        session.flush()
        audit(session, user, 'question.create', row.id, after=snapshot(row))
        return snapshot(row)

    def find(session, rid):
        row = session.get(InterviewQuestion, str(rid))
        if not row:
            raise HTTPException(404, '题目不存在')
        return row

    @app.put('/api/v1/admin/interview-questions/{rid}')
    def update(rid: UUID, payload: QuestionInput, user=Depends(admin_user, scope='function'), session=Depends(db, scope='function')):
        lock_catalogue(session)
        row = find(session, rid)
        before = snapshot(row)
        if payload.version != row.revision:
            raise HTTPException(409, '题目已更新，请重新读取后保存')
        row.payload = payload.model_dump(exclude={'version'})
        row.updated_at = now()
        session.flush()
        audit(session, user, 'question.update', row.id, before, snapshot(row))
        return snapshot(row)

    @app.delete('/api/v1/admin/interview-questions/{rid}', status_code=204)
    def remove(rid: UUID, user=Depends(admin_user, scope='function'), session=Depends(db, scope='function')):
        lock_catalogue(session)
        row = find(session, rid)
        audit(session, user, 'question.delete', row.id, before=snapshot(row))
        session.delete(row)
