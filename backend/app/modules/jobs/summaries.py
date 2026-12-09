"""岗位模块：管理岗位浏览、个人目标、求职期望及摘要。"""
import asyncio
import hashlib
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app.common.models import Resource
from app.core.database import now
from app.integrations import llm
from app.modules.jobs.models import SharedJob

VERSION = 'job-card-summary-v1'
logger = logging.getLogger(__name__)


class Point(BaseModel):
    text: str = Field(min_length=1, max_length=160)
    source: str = Field(min_length=1, max_length=1500)


class Summary(BaseModel):
    key: str
    duties: list[Point] = Field(max_length=2)
    qualifications: list[Point] = Field(max_length=2)

    @field_validator('duties', 'qualifications', mode='before')
    @classmethod
    def keep_card_points(cls, value):
        # Extra complete points can be dropped without cutting a sentence.
        return value[:2] if isinstance(value, list) else value


class Batch(BaseModel):
    summaries: list[Summary]


def fingerprint(job):
    return hashlib.sha256(json.dumps([VERSION, job.get('description', ''), job.get('description_quality', '')], ensure_ascii=False).encode()).hexdigest()


def prepare(job, previous=None):
    """根据 JD 指纹决定复用摘要或标记待生成；缺失和异常 JD 标记为不可用。"""
    job = dict(job)
    key = fingerprint(job)
    old = (previous or job).get('card_summary', {})
    if old.get('hash') == key and old.get('version') == VERSION:
        job['card_summary'] = old
    else:
        invalid = not str(job.get('description') or '').strip() or job.get('description_quality') in {'obfuscated', 'missing', 'needs_review'}
        job['card_summary'] = {'version': VERSION, 'hash': key, 'status': 'unavailable' if invalid else 'pending', 'duties': [], 'qualifications': [], 'attempts': 0}
    return job


@event.listens_for(Session, 'before_flush')
def mark_changed(session, *_):
    # Covers every ORM ingestion path, including standalone import commands.
    """在 ORM flush 前检测岗位新增及修改，使网页与命令行入库都触发摘要失效检查。"""
    for row in list(session.new) + list(session.dirty):
        if isinstance(row, SharedJob) or isinstance(row, Resource) and row.kind == 'job':
            prepared = prepare(row.payload)
            if prepared != row.payload:
                row.payload = prepared


def generate(jobs):
    """批量生成职责和要求摘要，校验输入岗位完整性及每条摘要的连续 JD 依据。"""
    result = llm.generate(Batch, '为每条岗位JD生成卡片摘要。duties是工作内容，qualifications是任职要求，分别最多2条，每条尽量20至45个中文字符。只总结原文，不推断、不补充；没有职责时duties为空，没有要求时qualifications为空。不得把学历、技能要求当作工作内容。排除公司介绍、联系方式、福利、宣传。保留重要限定与或/且关系。每条source必须引用JD连续原文以支持text。key原样返回，每个输入必须且只能返回一次。', {'jobs': [{'key': key, 'description': job['description']} for key, job in jobs.items()]})
    if len(result.summaries) != len(jobs) or {s.key for s in result.summaries} != set(jobs):
        raise ValueError('摘要返回的岗位不完整或重复')
    for summary in result.summaries:
        description = jobs[summary.key]['description']
        if any(point.source not in description for point in summary.duties + summary.qualifications):
            raise ValueError('摘要依据不是JD原文')
    return {s.key: s.model_dump(exclude={'key'}) for s in result.summaries}


def process(sessions, limit=100, concurrency=4, retry_failed=False, initialize=False):
    """调度摘要生产；PostgreSQL 使用数据库咨询锁，防止多进程重复生产同一批摘要。"""
    engine = sessions.kw['bind']
    if engine.dialect.name != 'postgresql':
        return _process(sessions, limit, concurrency, retry_failed, initialize)
    # One producer per database, including web workers and manual backfills.
    with engine.connect() as connection:
        locked = connection.scalar(text('SELECT pg_try_advisory_lock(721054018)'))
        if not locked:
            return {'ready': 0, 'failed': 0, 'stale': 0}
        try:
            return _process(sessions, limit, concurrency, retry_failed, initialize)
        finally:
            connection.execute(text('SELECT pg_advisory_unlock(721054018)'))


def _process(sessions, limit=100, concurrency=4, retry_failed=False, initialize=False):
    """按指纹合并相同 JD，分批调用模型；写回时核对指纹，避免旧摘要覆盖新 JD。"""
    grouped = {}
    with sessions.begin() as session:
        for model in (SharedJob, Resource):
            query = select(model)
            if model is Resource:
                query = query.where(Resource.kind == 'job')
            for row in session.scalars(query):
                if model is SharedJob and row.payload.get('database_name') == '综合就业数据库':
                    continue
                data = prepare(row.payload)
                if initialize and data != row.payload:
                    row.payload = data
                state = data['card_summary']
                eligible = state['status'] == 'pending' or retry_failed and state['status'] == 'failed' and state.get('attempts', 0) < 4
                if eligible and (initialize or row.payload.get('card_summary')):
                    key = state['hash']
                    if key not in grouped and len(grouped) >= limit:
                        continue
                    entry = grouped.setdefault(key, {'job': data, 'rows': []})
                    entry['rows'].append((model, row.id))
    keys = list(grouped)
    batches = [keys[i:i + 10] for i in range(0, len(keys), 10)]
    counts = {'ready': 0, 'failed': 0, 'stale': 0}
    stopped = Event()

    def run(batch):
        output, error = {}, ''
        if stopped.is_set():
            return {'ready': 0, 'failed': 0, 'stale': 0}
        for attempt in range(2):
            try:
                output = generate({key: grouped[key]['job'] for key in batch})
                break
            except (llm.ModelError, ValueError) as exc:
                error = exc.code if isinstance(exc, llm.ModelError) else str(exc)
                if error in {'quota', 'authentication', 'configuration', 'not_configured'}:
                    stopped.set()
                    break
                if attempt == 0:
                    time.sleep(1)
        local = {'ready': 0, 'failed': 0, 'stale': 0}
        with sessions.begin() as session:
            for key in batch:
                for model, row_id in grouped[key]['rows']:
                    row = session.get(model, row_id, with_for_update=True)
                    if not row or fingerprint(row.payload) != key:
                        local['stale'] += 1
                        continue
                    state = prepare(row.payload)['card_summary']
                    ready = key in output
                    state = {**state, **output.get(key, {}), 'status': 'ready' if ready else 'failed', 'attempts': state.get('attempts', 0) + 1, 'updated_at': now(), 'error': '' if ready else error}
                    row.payload = {**row.payload, 'card_summary': state}
                    local['ready' if ready else 'failed'] += 1
        return local

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for result in pool.map(run, batches):
            for key, value in result.items():
                counts[key] += value
    return counts


async def worker(sessions):
    """后台周期处理待生成摘要，任务与单次岗位读取请求解耦。"""
    while True:
        try:
            if os.getenv('JOB_SUMMARIES_ENABLED', 'true').lower() == 'true' and llm.public_config()['model_configured']:
                await asyncio.to_thread(process, sessions, 40)
        except Exception:
            logger.exception('Job summary worker failed')
        await asyncio.sleep(15)
