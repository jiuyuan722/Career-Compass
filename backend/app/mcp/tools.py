"""Internal MCP tools backed by PostgreSQL/SQLite with strict owner isolation."""
import re
from uuid import uuid4

from sqlalchemy import select

from app.common.models import Resource
from app.core.database import now
from app.modules.interviews.models import InterviewMemory, InterviewQuestion

MAX_TOOL_TEXT = 4000


def _tokenize(text: str) -> set[str]:
    text = (text or '').casefold()
    parts = re.findall(r'[a-z][a-z0-9+#.-]*|[\u4e00-\u9fff]{2,}', text)
    tokens: set[str] = set()
    for part in parts:
        if re.search(r'[\u4e00-\u9fff]', part):
            tokens.add(part)
            for idx in range(len(part) - 1):
                tokens.add(part[idx:idx + 2])
        else:
            tokens.add(part)
    return tokens


def infer_job_family(job: dict) -> str:
    """将岗位归一化为稳定的岗位方向标签，用于跨场次弱项记忆聚合。"""
    raw = ' '.join(
        str(job.get(field) or '')
        for field in ('job_function', 'title', 'industry')
    ).casefold()
    rules = [
        ('backend', ('后端', 'java', 'python', 'go', 'golang', 'c++', '服务端', '架构', '数据库', 'django', 'fastapi', 'spring')),
        ('frontend', ('前端', 'vue', 'react', 'typescript', 'javascript', 'web', '小程序', 'h5')),
        ('ai_algorithm', ('算法', '大模型', 'llm', 'nlp', 'cv', '机器学习', '深度学习', 'ai', '人工智能', 'agent')),
        ('data', ('数据', 'bi', '数仓', 'etl', 'sql', '分析', '挖掘')),
        ('qa_test', ('测试', 'qa', '测开', '质量', '自动化测试')),
        ('product', ('产品经理', '产品', '需求', '原型')),
        ('design', ('设计', 'ui', 'ux', '交互', '视觉')),
        ('operations', ('运营', '增长', '营销', '市场', '推广', '内容')),
        ('finance_legal', ('财务', '会计', '审计', '金融', '法务', '合规', '风控')),
        ('hr_admin', ('人力', 'hr', '招聘', '行政')),
    ]
    for family, keywords in rules:
        if any(word in raw for word in keywords):
            return family
    return 'general'


def search_question_bank(
    sessions,
    job_keywords: list[str] | None = None,
    module: str = '',
    query_text: str = '',
    exclude_ids: list[str] | None = None,
    limit: int = 5,
) -> list[dict]:
    """混合检索后台面试题库：关键词匹配 + 词元语义重叠（RRF 融合）。"""
    limit = max(1, min(int(limit or 5), 10))
    excluded = set(exclude_ids or [])
    kw_list = [k.strip().casefold() for k in (job_keywords or []) if str(k).strip()]
    query_tokens = _tokenize(' '.join([query_text or '', *kw_list]))

    with sessions() as session:
        rows = list(session.scalars(select(InterviewQuestion)))

    scored_kw: list[tuple[float, dict]] = []
    scored_sem: list[tuple[float, dict]] = []
    items_by_id: dict[str, dict] = {}

    for row in rows:
        if row.id in excluded:
            continue
        payload = row.payload or {}
        if payload.get('enabled') is False:
            continue
        if module and payload.get('module') and payload.get('module') != module:
            continue
        item = {
            'id': row.id,
            'question': str(payload.get('question') or '')[:500],
            'module': str(payload.get('module') or ''),
            'indicator_ids': list(payload.get('indicator_ids') or [])[:5],
            'job_keywords': list(payload.get('job_keywords') or [])[:10],
            'knowledge_points': list(payload.get('knowledge_points') or [])[:10],
            'reference_answer': str(payload.get('reference_answer') or '')[:1200],
            'reference_points': list(payload.get('reference_points') or [])[:8],
            'anchors': list(payload.get('anchors') or [])[:5],
        }
        if not item['question']:
            continue
        items_by_id[row.id] = item
        haystack = ' '.join([
            item['question'],
            ' '.join(item['job_keywords']),
            ' '.join(item['knowledge_points']),
        ]).casefold()
        kw_hits = sum(1 for kw in kw_list if kw in haystack)
        scored_kw.append((float(kw_hits), item))

        doc_tokens = _tokenize(haystack)
        overlap = len(query_tokens & doc_tokens) / max(1, len(query_tokens)) if query_tokens else 0.0
        scored_sem.append((overlap, item))

    if not items_by_id:
        return []

    scored_kw.sort(key=lambda pair: pair[0], reverse=True)
    scored_sem.sort(key=lambda pair: pair[0], reverse=True)

    rrf: dict[str, float] = {rid: 0.0 for rid in items_by_id}
    for rank, (score, item) in enumerate(scored_kw, 1):
        if score > 0:
            rrf[item['id']] += 1.0 / (60 + rank)
    for rank, (score, item) in enumerate(scored_sem, 1):
        if score > 0:
            rrf[item['id']] += 1.0 / (60 + rank)

    ranked_ids = sorted(items_by_id, key=lambda rid: rrf[rid], reverse=True)
    return [items_by_id[rid] for rid in ranked_ids[:limit]]


def get_resume_section(
    sessions,
    owner_id: str,
    resume_version_id: str,
    section: str = 'projects',
) -> dict:
    """按 owner_id 强隔离读取简历指定区块，防止全量简历在每轮重复膨胀。"""
    allowed_sections = {'projects', 'work', 'skills', 'education', 'certificates', 'advantages', 'personal', 'all'}
    target = section if section in allowed_sections else 'projects'
    with sessions() as session:
        row = session.scalar(
            select(Resource).where(
                Resource.id == str(resume_version_id),
                Resource.owner_id == str(owner_id),
                Resource.kind == 'version',
            )
        )
    if row is None:
        return {'found': False, 'section': target, 'content': ''}
    payload = row.payload or {}
    content = payload.get('content') or {}
    if target == 'all':
        return {
            'found': True,
            'section': 'all',
            'content': str(payload.get('text') or '')[:MAX_TOOL_TEXT],
        }
    value = content.get(target)
    if isinstance(value, list):
        formatted = []
        for entry in value[:8]:
            if isinstance(entry, dict):
                formatted.append({
                    'title': str(entry.get('title') or '')[:120],
                    'organization': str(entry.get('organization') or '')[:120],
                    'role': str(entry.get('role') or '')[:120],
                    'start': str(entry.get('start') or '')[:40],
                    'end': str(entry.get('end') or '')[:40],
                    'description': str(entry.get('description') or '')[:800],
                })
        return {'found': True, 'section': target, 'entries': formatted}
    if isinstance(value, dict):
        sanitized = {k: str(v)[:120] for k, v in value.items() if k not in {'phone', 'email', 'wechat'}}
        return {'found': True, 'section': target, 'content': sanitized}
    return {'found': True, 'section': target, 'content': str(value or '')[:MAX_TOOL_TEXT]}


def get_job_matching_gaps(
    sessions,
    owner_id: str,
    resume_version_id: str,
    job_id: str,
) -> dict:
    """读取简历与目标岗位的薄弱/未覆盖要求，用于面试定向攻防。"""
    with sessions() as session:
        version_row = session.scalar(
            select(Resource).where(
                Resource.id == str(resume_version_id),
                Resource.owner_id == str(owner_id),
                Resource.kind == 'version',
            )
        )
        job_row = session.scalar(
            select(Resource).where(
                Resource.id == str(job_id),
                Resource.owner_id == str(owner_id),
                Resource.kind == 'job',
            )
        )
    if version_row is None or job_row is None:
        return {'found': False, 'gaps': []}

    resume_text = str((version_row.payload or {}).get('text') or '').casefold()
    resume_tokens = _tokenize(resume_text)
    job_payload = job_row.payload or {}
    reqs = job_payload.get('requirements') or []
    profile_reqs = ((job_payload.get('matching_profile') or {}).get('requirements') or [])

    candidates = []
    for item in profile_reqs or reqs:
        if not isinstance(item, dict):
            continue
        label = str(item.get('label') or item.get('text') or '').strip()
        if not label:
            continue
        req_tokens = _tokenize(label)
        overlap = len(req_tokens & resume_tokens) / max(1, len(req_tokens)) if req_tokens else 0.0
        if overlap < 0.45:
            candidates.append({
                'requirement': label[:200],
                'category': str(item.get('dimension') or item.get('category') or 'skill'),
                'importance': str(item.get('importance') or ('core' if item.get('required') else 'important')),
                'coverage': round(overlap, 2),
            })

    candidates.sort(key=lambda x: (0 if x['importance'] == 'core' else 1, x['coverage']))
    return {
        'found': True,
        'job_title': str(job_payload.get('title') or '')[:120],
        'gaps': candidates[:8],
    }


def get_candidate_memory(sessions, owner_id: str, job_family: str) -> dict:
    """读取用户在该岗位方向的历史面试薄弱项与改进趋势。"""
    family = (job_family or 'general').strip() or 'general'
    with sessions() as session:
        row = session.scalar(
            select(InterviewMemory).where(
                InterviewMemory.owner_id == str(owner_id),
                InterviewMemory.job_family == family,
            )
        )
    if row is None:
        return {
            'found': False,
            'job_family': family,
            'session_count': 0,
            'weak_indicators': [],
            'recurring_issues': [],
        }
    weak_map = row.weak_indicators or {}
    ranked = sorted(
        (
            {
                'indicator_id': key,
                'label': str(val.get('label') or key),
                'avg_score': round(float(val.get('avg_score', 0.0)), 2),
                'low_count': int(val.get('low_count', 0)),
            }
            for key, val in weak_map.items()
            if isinstance(val, dict)
        ),
        key=lambda item: (item['avg_score'], -item['low_count']),
    )
    return {
        'found': True,
        'job_family': family,
        'session_count': int(row.session_count or 0),
        'weak_indicators': ranked[:6],
        'recurring_issues': list(row.recurring_issues or [])[:8],
        'updated_at': row.updated_at,
    }


def save_candidate_memory(
    sessions,
    owner_id: str,
    job_family: str,
    indicator_scores: list[dict] | None = None,
    recurring_issues: list[str] | None = None,
) -> dict:
    """面试结束后将本场指标表现与高频问题沉淀到跨场记忆表。"""
    family = (job_family or 'general').strip() or 'general'
    with sessions() as session:
        row = session.scalar(
            select(InterviewMemory).where(
                InterviewMemory.owner_id == str(owner_id),
                InterviewMemory.job_family == family,
            )
        )
        if row is None:
            row = InterviewMemory(
                id=str(uuid4()),
                owner_id=str(owner_id),
                job_family=family,
                weak_indicators={},
                recurring_issues=[],
                session_count=0,
                updated_at=now(),
            )
            session.add(row)

        weak_map = dict(row.weak_indicators or {})
        for item in indicator_scores or []:
            ind_id = str(item.get('id') or item.get('indicator_id') or '').strip()
            raw = item.get('raw_score')
            if not ind_id or raw is None:
                continue
            raw_val = float(raw)
            prev = dict(weak_map.get(ind_id) or {})
            prev_n = int(prev.get('samples', 0))
            prev_avg = float(prev.get('avg_score', 0.0))
            new_n = prev_n + 1
            new_avg = (prev_avg * prev_n + raw_val) / new_n
            low_count = int(prev.get('low_count', 0)) + (1 if raw_val <= 2.5 else 0)
            weak_map[ind_id] = {
                'label': str(item.get('label') or prev.get('label') or ind_id),
                'avg_score': round(new_avg, 2),
                'samples': new_n,
                'low_count': low_count,
            }

        merged_issues: list[str] = []
        seen: set[str] = set()
        for text in [*(recurring_issues or []), *(row.recurring_issues or [])]:
            clean = str(text or '').strip()[:160]
            if clean and clean.casefold() not in seen:
                seen.add(clean.casefold())
                merged_issues.append(clean)
            if len(merged_issues) >= 12:
                break

        row.weak_indicators = weak_map
        row.recurring_issues = merged_issues
        row.session_count = int(row.session_count or 0) + 1
        row.updated_at = now()
        session.commit()
        return {
            'saved': True,
            'job_family': family,
            'session_count': row.session_count,
        }
