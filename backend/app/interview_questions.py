"""Internal question catalogue. No UI and no model database access."""
from uuid import UUID, uuid4
from typing import Literal
from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from .database import InterviewQuestion, now
from .interview_v2 import rubric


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

    @model_validator(mode='after')
    def validate_fields(self):
        keys = {i['id'] for i in rubric() if i['module'] == self.module}
        if not set(self.indicator_ids) <= keys or len(set(self.indicator_ids)) != len(self.indicator_ids):
            raise ValueError('指标必须属于指定模块且不能重复')
        if any(not s.strip() for s in [self.question, self.reference_answer, *self.reference_points, *self.anchors, *self.job_keywords]):
            raise ValueError('题目与参考内容不能只含空白')
        return self


def snapshot(row):
    return {**row.payload, 'id': row.id, 'version': row.revision,
            'created_at': row.created_at, 'updated_at': row.updated_at}


def matching(session, job):
    # Snapshot candidates once; later catalogue edits never change a running interview.
    text = (job.get('title', '') + ' ' + job.get('description', '')).casefold()
    return [snapshot(row) for row in session.scalars(select(InterviewQuestion).order_by(InterviewQuestion.created_at, InterviewQuestion.id))
            if not row.payload['job_keywords'] or any(k.casefold() in text for k in row.payload['job_keywords'])]


def install(app, admin_user, db):
    @app.get('/api/v1/admin/interview-questions')
    def listing(user=Depends(admin_user, scope='function'), session=Depends(db, scope='function')):
        return [snapshot(row) for row in session.scalars(select(InterviewQuestion).order_by(InterviewQuestion.updated_at.desc()))]

    @app.post('/api/v1/admin/interview-questions', status_code=201)
    def create(payload: QuestionInput, user=Depends(admin_user, scope='function'), session=Depends(db, scope='function')):
        row = InterviewQuestion(id=str(uuid4()), payload=payload.model_dump(exclude={'version'}))
        session.add(row)
        session.flush()
        return snapshot(row)

    def find(session, rid):
        row = session.get(InterviewQuestion, str(rid))
        if not row:
            raise HTTPException(404, '题目不存在')
        return row

    @app.put('/api/v1/admin/interview-questions/{rid}')
    def update(rid: UUID, payload: QuestionInput, user=Depends(admin_user, scope='function'), session=Depends(db, scope='function')):
        row = find(session, rid)
        if payload.version != row.revision:
            raise HTTPException(409, '题目已更新，请重新读取后保存')
        row.payload = payload.model_dump(exclude={'version'})
        row.updated_at = now()
        session.flush()
        return snapshot(row)

    @app.delete('/api/v1/admin/interview-questions/{rid}', status_code=204)
    def remove(rid: UUID, user=Depends(admin_user, scope='function'), session=Depends(db, scope='function')):
        session.delete(find(session, rid))
