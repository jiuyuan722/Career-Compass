"""匹配模块：协调检索、证据核验、规则计分和结果复用。
应用服务负责业务流程；共享依赖由当前应用的 AppContext 注入。"""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.common.context import AppContext

import json
import os
from queue import Queue
from threading import Event, Thread
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import or_, select

from app.common.models import Resource
from app.integrations import documents as documents
from app.integrations import llm as llm
from app.modules.jobs import filters as job_filters
from app.modules.jobs.models import SharedJob
from app.modules.matching import engine as job_matching
from app.modules.matching import legacy as analysis
from app.modules.matching.schemas import MatchInput, RecommendationInput, TailorInput
from app.modules.matching.skills import (
    extract_job_hard_thresholds,
    extract_resume_hard_profile,
    hard_conflict_result,
    passes_hard_thresholds,
    resume_embedding_text,
)
from app.modules.users.models import User


class Service:
    def __init__(self, context: "AppContext"):
        self.context = context

    def confirmed_inputs(self, session, user, payload):
        version = self.context.resources.resource(session, user, payload.resume_version_id, 'version').payload
        job = self.context.resources.resource(session, user, payload.job_id, 'job').payload
        if version['status'] != 'confirmed' or job['status'] != 'confirmed':
            raise HTTPException(409, '请先确认简历版本和岗位要求')
        analysis.metadata(payload.mode)
        return version, job

    def recommend(self, payload: RecommendationInput, user, session):
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() != 'true':
            raise HTTPException(503, '共享岗位推荐暂未开放')
        version = self.context.resources.resource(session, user, payload.resume_version_id, 'version').payload
        if version['status'] != 'confirmed':
            raise HTTPException(409, '请先确认简历版本')
        groups, expectation_groups = self.context.services.jobs.filter_groups(session, user, payload)
        rows = session.scalars(select(SharedJob).order_by(SharedJob.updated_at.desc()))
        ranked = []
        excluded_count = 0
        for row in rows:
            job = row.payload
            if not self.context.services.jobs.catalogue_visible(job):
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
        record = self.context.resources.put(session, user, 'recommendation', snapshot)
        return record.payload

    def matching_resume(self, session, user, version_id):
        """仅接受有文本且为当前已保存版本的简历，避免对过期或未保存版本进行匹配。"""
        record = self.context.resources.resource(session, user, version_id, 'version')
        if record.payload.get('status') != 'confirmed' or not record.payload.get('text', '').strip():
            raise HTTPException(409, '请选择已保存的简历')
        siblings = self.context.resources.collection(session, user, 'version', record.parent_id)
        latest = max((r for r in siblings if r.payload.get('status') != 'parse_failed'), key=lambda r: r.payload.get('number', 0), default=record)
        if latest.id != record.id:
            raise HTTPException(409, '请选择当前已保存的简历')
        return record.payload

    def execute_recommendations(self, payload, user, session, progress=None):
        """先复用相同输入的快照；未命中时筛选岗位、召回、核验并保存最多 50 个结果。
        progress 接收已核验的阶段结果，最终排名按完整结果统一排序。"""
        if os.getenv('SHARED_JOBS_ENABLED', 'true').lower() != 'true':
            raise HTTPException(503, '共享岗位推荐暂未开放')
        version = self.matching_resume(session, user, payload.resume_version_id)
        groups, expectation_groups = self.context.services.jobs.filter_groups(session, user, payload)
        criteria = {**payload.model_dump(mode='json'), 'expectation_groups': expectation_groups}
        cat_cache = job_matching.get_catalogue_cache(session)
        snapshot_criteria = {**criteria, 'resolved_groups': [group.model_dump(mode='json') for group in groups]}
        if getattr(job_matching.snapshot_key, '__module__', '') == job_matching.__name__:
            snapshot_key = job_matching.snapshot_key(session, version, user.id, snapshot_criteria, cache=cat_cache)
        else:
            snapshot_key = job_matching.snapshot_key(session, version, user.id, snapshot_criteria)
        previous = job_matching.cached(session, snapshot_key)
        if previous:
            record = session.get(Resource, previous['result_id'])
            if record is not None and record.owner_id == user.id and record.kind == 'job_matching':
                ids = [item['job']['id'] for item in record.payload['jobs']]
                current = {row.id: row.payload for row in session.scalars(select(SharedJob).where(SharedJob.id.in_(ids)))} if ids else {}
                return {**record.payload, 'jobs': [{**item, 'job': {**current[item['job']['id']], 'id': item['job']['id']}} for item in record.payload['jobs']]}
        source_jobs = (
            cat_cache['jobs']
            if cat_cache is not None
            else [
                {**row.payload, 'id': row.id}
                for row in session.scalars(
                    select(SharedJob).where(
                        or_(
                            SharedJob.payload['database_name'].as_string().is_(None),
                            SharedJob.payload['database_name'].as_string() != '综合就业数据库',
                        )
                    )
                )
            ]
        )
        resume_hard = extract_resume_hard_profile(version)
        hard_map = (cat_cache or {}).get('hard_thresholds') or {}
        jobs = [
            job
            for job in source_jobs
            if self.context.services.jobs.catalogue_visible(job)
            and job.get('description_quality') not in {'missing', 'obfuscated', 'needs_review'}
            and job.get('matching_profile_status') != 'insufficient'
            and any(job_filters.meets_constraints(job, group) for group in groups)
            and passes_hard_thresholds(resume_hard, hard_map.get(job['id']) or extract_job_hard_thresholds(job))
        ]
        limit = job_matching.result_limit()
        rec_criteria = {**payload.model_dump(mode='json'), 'expectation_groups': expectation_groups}
        if getattr(job_matching.recommendation_key, '__module__', '') == job_matching.__name__:
            cache_key = job_matching.recommendation_key(jobs, version, user.id, rec_criteria, cache=cat_cache)
        else:
            cache_key = job_matching.recommendation_key(jobs, version, user.id, rec_criteria)
        saved = job_matching.cached(session, cache_key)
        ranked = saved['jobs'] if saved is not None else []
        if saved is not None:
            current_jobs = {job['id']: job for job in jobs}
            ranked = [{**item, 'job': current_jobs[item['job']['id']]} for item in ranked if item['job']['id'] in current_jobs]
        if saved is None:
            if jobs:
                if getattr(job_matching.candidates, '__module__', '') == job_matching.__name__:
                    candidates = job_matching.candidates(session, jobs, version, user.id, cache=cat_cache)
                else:
                    candidates = job_matching.candidates(session, jobs, version, user.id)
                # Persist shared vectors independently of private scoring, avoiding
                # rebuilding an otherwise successful index after model failure.
                session.commit()
                # 二次细粒度硬冲突前置过滤：仅扫描粗召回前 120 条（避免全表循环）
                eligible_candidates = []
                for job in candidates[:max(120, limit * 4)]:
                    if job.get('matching_profile_status') == 'insufficient':
                        continue
                    try:
                        profile = job_matching.stored_profile(job)
                        if hard_conflict_result(version, job, profile) is not None:
                            continue
                    except Exception:
                        pass
                    eligible_candidates.append(job)
                rerank_pool = min(len(eligible_candidates), max(limit * 3, min(120, int(os.getenv('MATCH_RERANK_POOL', '60')))))
                eval_batch_size = max(limit, min(24, int(os.getenv('MATCH_CANDIDATE_COUNT', '20'))))
                rerank_query = resume_embedding_text(version)

                def _call_rerank(batch_jobs):
                    if getattr(job_matching.rerank, '__module__', '') == job_matching.__name__:
                        return job_matching.rerank(batch_jobs, rerank_query, session=session, owner=user.id)
                    return job_matching.rerank(batch_jobs, rerank_query)

                def _sort_key(item):
                    return (-item['priority_score'], -item.get('rerank_score', 0.0), -(item['coverage'] or 0.0), item['job']['id'])

                cursor = 0
                while cursor < len(eligible_candidates) and len(ranked) < limit:
                    pool_end = min(cursor + rerank_pool, len(eligible_candidates))
                    reranked = _call_rerank(eligible_candidates[cursor:pool_end])
                    sub_cursor = 0
                    while sub_cursor < len(reranked) and len(ranked) < limit:
                        sub_end = min(sub_cursor + eval_batch_size, len(reranked))
                        def publish(items):
                            combined = sorted(ranked + items, key=_sort_key)[:limit]
                            progress({'id': '', 'jobs': combined, 'criteria': {**payload.model_dump(mode='json')}, 'engine': job_matching.VERSION, 'note': '', 'resume_name': version.get('name', ''), 'resume_version_id': version['id']})
                        ranked.extend(job_matching.match_many(session, reranked[sub_cursor:sub_end], version, user.id, **({'progress': publish} if progress else {})))
                        sub_cursor = sub_end
                    cursor = pool_end
            ranked.sort(key=lambda item: (-item['priority_score'], -item.get('rerank_score', 0.0), -(item['coverage'] or 0.0), item['job']['id']))
            job_matching.store(session, cache_key, 'recommendation', {'jobs': ranked[:limit]}, user.id)
        snapshot = {'resume_version_id': version['id'], 'resume_name': version.get('name', ''), 'resume_snapshot': version, 'criteria': {**payload.model_dump(mode='json'), 'expectation_groups': expectation_groups}, 'jobs': ranked[:limit], 'excluded_count': len(jobs) - len(ranked[:limit]), 'engine': job_matching.VERSION, 'note': ''}
        result = self.context.resources.put(session, user, 'job_matching', snapshot).payload
        job_matching.store(session, snapshot_key, 'recommendation_snapshot', {'result_id': result['id']}, user.id)
        return result

    def matching_recommendations(self, payload: RecommendationInput, request: Request, user, session):
        """按 Accept 选择同步结果或 NDJSON 增量结果；流式工作线程持有独立数据库事务。"""
        if 'application/x-ndjson' not in request.headers.get('accept', ''):
            return self.execute_recommendations(payload, user, session)
        # Validate ownership before opening a successful HTTP stream. The worker
        # owns its transaction; request-scoped sessions close before streaming.
        self.matching_resume(session, user, payload.resume_version_id)
        self.context.services.jobs.filter_groups(session, user, payload)
        owner = user.id
        events = Queue()
        stopped = Event()
        def publish(value):
            if stopped.is_set():
                raise RuntimeError('matching cancelled')
            events.put({'type': 'progress', 'result': value})
        def work():
            try:
                with self.context.sessions() as worker:
                    result = self.execute_recommendations(payload, worker.get(User, owner), worker, publish)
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

    def matching_detail(self, result_id: UUID, job_id: UUID, user, session):
        """读取当次匹配保存的分数及证据，不重新调用模型，保持详情与卡片一致。"""
        result = self.context.resources.resource(session, user, result_id, 'job_matching').payload
        item = next((item for item in result['jobs'] if item['job']['id'] == str(job_id)), None)
        if item is None:
            raise HTTPException(404, '匹配结果不存在')
        return {**item, 'resume_name': result['resume_name'], 'resume_version_id': result['resume_version_id'], 'engine': result['engine']}

    def matching_target(self, payload: MatchInput, user, session):
        """对选定简历和单个目标岗位使用同一核验评分能力，保存并返回独立匹配详情。"""
        version = self.matching_resume(session, user, payload.resume_version_id)
        target = self.context.resources.resource(session, user, payload.job_id, 'job').payload
        job = {**target.get('source_snapshot', {}), **target, 'id': str(payload.job_id)}
        if not job.get('description', '').strip() or target.get('description_warning'):
            raise HTTPException(409, '岗位JD缺失或异常，暂无法匹配')
        item = job_matching.match_many(session, [job], version, user.id, single=True)[0]
        result = self.context.resources.put(session, user, 'job_matching', {'resume_version_id': version['id'], 'resume_name': version.get('name', ''), 'jobs': [item], 'engine': job_matching.VERSION})
        return {**item, 'resume_name': version.get('name', ''), 'resume_version_id': version['id'], 'engine': job_matching.VERSION, 'result_id': result.id}

    def tailor_resume(self, payload: TailorInput, user, session):
        """基于已核验的匹配差距生成千岗千面简历改写建议，相同输入复用缓存。"""
        version = self.matching_resume(session, user, payload.resume_version_id)
        shared = session.get(SharedJob, str(payload.job_id))
        if shared is not None and self.context.services.jobs.catalogue_visible(shared.payload):
            job = {**shared.payload, 'id': shared.id}
        else:
            target = self.context.resources.resource(session, user, payload.job_id, 'job').payload
            job = {**target.get('source_snapshot', {}), **target, 'id': str(payload.job_id)}
        cache_key = job_matching.digest(['tailor-v1', user.id, version['id'], version['text'], job['id'], job.get('description', ''), payload.items])
        previous = job_matching.cached(session, cache_key)
        if previous is not None:
            return previous
        result = job_matching.tailor_resume(version, job, payload.items)
        job_matching.store(session, cache_key, 'tailor', result, user.id)
        return result

    def recommendations(self, user, session):
        return [row.payload for row in self.context.resources.collection(session, user, 'recommendation')]

    def recommendation(self, recommendation_id: UUID, user, session):
        return self.context.resources.resource(session, user, recommendation_id, 'recommendation').payload

    def match(self, payload: MatchInput, user, session):
        version, job = self.confirmed_inputs(session, user, payload)
        model_config = llm.resolve() if payload.mode == 'model' else None
        items = analysis.match_items(version, job, payload.mode, model_config)
        score, dimensions, coverage = analysis.scores(items)
        result = {'resume_version_id': version['id'], 'job_id': job['id'], 'resume_snapshot': version, 'job_snapshot': job, 'score': score, 'dimensions': dimensions, 'coverage': coverage, 'items': items, **analysis.metadata(payload.mode, model_config)}
        result['diagnosis'] = analysis.diagnosis({**result, 'id': ''}, model_config)
        record = self.context.resources.put(session, user, 'report', result)
        record.payload = {**record.payload, 'diagnosis': {**result['diagnosis'], 'report_id': record.id}}
        return record.payload

    def reports(self, user, session):
        return [r.payload for r in self.context.resources.collection(session, user, 'report')]

    def report(self, report_id: UUID, user, session):
        return self.context.resources.resource(session, user, report_id, 'report').payload

    def diagnose(self, report_id: UUID, user, session):
        return self.context.resources.resource(session, user, report_id, 'report').payload['diagnosis']

    def export_report(self, report_id: UUID, user, session):
        data = self.context.resources.resource(session, user, report_id, 'report').payload
        return JSONResponse(data, headers={'Content-Disposition': f'attachment; filename="career-report-{report_id}.json"'})
