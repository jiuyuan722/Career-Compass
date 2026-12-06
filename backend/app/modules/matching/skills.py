"""Skill synonym normalization, BM25 lexical scoring, resume text denoising, and hard-conflict pre-check."""
import math
import re
from collections import Counter

from app.modules.jobs.filters import EDUCATION

# 轻量技能同义词与缩写归一化表（解决“同义不同词”召回漏检）
SKILL_ALIASES = {
    'k8s': 'kubernetes',
    'pg': 'postgresql',
    'pgsql': 'postgresql',
    'postgres': 'postgresql',
    'py': 'python',
    'ts': 'typescript',
    'js': 'javascript',
    'es6': 'javascript',
    'nodejs': 'node',
    'node.js': 'node',
    'vue3': 'vue',
    'vue2': 'vue',
    'vuejs': 'vue',
    'vue.js': 'vue',
    'reactjs': 'react',
    'react.js': 'react',
    'nextjs': 'next.js',
    'springboot': 'spring',
    'springcloud': 'spring',
    'golang': 'go',
    'cpp': 'c++',
    '大模型': '大语言模型',
    'llm': '大语言模型',
    'aigc': '大语言模型',
    'rag': '检索增强生成',
    '微服务': '分布式',
    '消息队列': 'mq',
    'rabbitmq': 'mq',
    'rocketmq': 'mq',
    'kafka': 'mq',
    '容器化': 'docker',
    '容器': 'docker',
    'ci/cd': 'devops',
    'cicd': 'devops',
    '数据分析': 'sql',
    '数仓': '数据仓库',
    '机器学习': '算法',
    '深度学习': '算法',
    'pytorch': '深度学习',
    'tensorflow': '深度学习',
    'figma': '原型设计',
    'axure': '原型设计',
}

# 高频低区分度停用词（防止“负责/熟悉/工作”稀释硬技能权重）
STOP_TOKENS = {
    '负责', '熟悉', '掌握', '了解', '具备', '具有', '熟练', '能够', '参与', '进行',
    '工作', '能力', '经验', '岗位', '要求', '职责', '相关', '良好', '优秀', '沟通',
    '团队', '协作', '合作', '精神', '意识', '问题', '解决', '完成', '推动', '优化',
    '系统', '项目', '开发', '设计', '管理', '支持', '使用', '以及', '以上', '优先',
    '专业', '学历', '本科', '硕士', '博士', '大专', '应届', '实习', '全职', '公司',
}

TOKEN_PATTERN = re.compile(r'[a-z][a-z0-9+#.-]*|[\u4e00-\u9fff]{2,}')


def normalized_tokens(text: str) -> list[str]:
    """提取词元、做技能同义词归一化并过滤高频停用词（保留频次用于 BM25）。"""
    raw = (text or '').casefold()
    result: list[str] = []
    for part in TOKEN_PATTERN.findall(raw):
        if re.search(r'[\u4e00-\u9fff]', part):
            mapped = SKILL_ALIASES.get(part)
            if mapped and mapped not in STOP_TOKENS:
                result.append(mapped)
            if part not in STOP_TOKENS:
                if len(part) <= 4:
                    result.append(part)
                for idx in range(len(part) - 1):
                    bigram = part[idx:idx + 2]
                    if bigram not in STOP_TOKENS:
                        result.append(SKILL_ALIASES.get(bigram, bigram))
        else:
            canonical = SKILL_ALIASES.get(part, part)
            if canonical not in STOP_TOKENS:
                result.append(canonical)
    return result


def bm25_scores(query_text: str, docs: list[tuple[str, str]], k1: float = 1.5, b: float = 0.75) -> dict[str, float]:
    """对候选文档列表计算标准 BM25（含 IDF 加权与技能归一化），返回 {doc_id: score}。"""
    if not docs:
        return {}
    query_terms = set(normalized_tokens(query_text))
    if not query_terms:
        return {doc_id: 0.0 for doc_id, _ in docs}

    doc_counters: dict[str, Counter] = {}
    doc_lengths: dict[str, int] = {}
    df: Counter = Counter()

    for doc_id, text in docs:
        terms = normalized_tokens(text)
        counts = Counter(terms)
        doc_counters[doc_id] = counts
        doc_lengths[doc_id] = len(terms)
        for term in counts:
            if term in query_terms:
                df[term] += 1

    total_docs = len(docs)
    avgdl = sum(doc_lengths.values()) / max(1, total_docs)
    scores: dict[str, float] = {}

    for doc_id, counts in doc_counters.items():
        dl = doc_lengths[doc_id]
        score = 0.0
        for term in query_terms:
            tf = counts.get(term, 0)
            if not tf:
                continue
            idf = math.log(1.0 + (total_docs - df[term] + 0.5) / (df[term] + 0.5))
            denom = tf + k1 * (1.0 - b + b * (dl / max(1.0, avgdl)))
            score += idf * (tf * (k1 + 1.0)) / denom
        scores[doc_id] = score
    return scores


def resume_embedding_text(resume: dict) -> str:
    """优先拼接结构化简历核心区块用于向量编码，剔除联系方式和冗余模板噪音。"""
    content = (resume or {}).get('content')
    if not isinstance(content, dict):
        return str((resume or {}).get('text') or '')[:6000]

    parts: list[str] = []
    personal = content.get('personal') or {}
    if isinstance(personal, dict) and personal.get('identity'):
        parts.append(f"身份：{personal['identity']}")

    for key, label in (
        ('education', '教育背景'),
        ('skills', '专业技能'),
        ('projects', '项目经历'),
        ('work', '工作与实习经历'),
        ('certificates', '资格证书'),
    ):
        entries = content.get(key) or []
        if not isinstance(entries, list) or not entries:
            continue
        lines = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            fields = [
                str(entry.get(f) or '').strip()
                for f in ('title', 'organization', 'role', 'major', 'degree', 'description')
                if str(entry.get(f) or '').strip()
            ]
            if fields:
                lines.append(' '.join(fields))
        if lines:
            parts.append(f"{label}：" + '；'.join(lines))

    advantages = str(content.get('advantages') or '').strip()
    if advantages:
        parts.append(f"个人优势：{advantages}")

    combined = '\n'.join(parts).strip()
    return (combined or str((resume or {}).get('text') or ''))[:6000]


def _resume_highest_education(resume: dict) -> tuple[int | None, str]:
    """从简历结构化教育经历或正文中识别明确最高学历等级及原文片段。"""
    best_level = None
    best_quote = ''
    content = (resume or {}).get('content')
    if isinstance(content, dict):
        for entry in content.get('education') or []:
            if not isinstance(entry, dict):
                continue
            text = ' '.join(str(entry.get(k) or '') for k in ('degree', 'organization', 'major', 'description'))
            for name, level in EDUCATION.items():
                if name in text and (best_level is None or level > best_level):
                    best_level = level
                    best_quote = name
    if best_level is not None:
        return best_level, best_quote
    raw = str((resume or {}).get('text') or '')
    for name, level in EDUCATION.items():
        if name in raw and (best_level is None or level > best_level):
            best_level = level
            best_quote = name
    return best_level, best_quote


def _required_education_level(text: str) -> int | None:
    clean = (text or '').strip()
    if not clean or any(word in clean for word in ('不限', '优先', '无学历要求')):
        return None
    levels = [level for name, level in EDUCATION.items() if name in clean]
    return min(levels) if levels else None


def _is_student_or_graduate(resume: dict) -> tuple[bool, str]:
    content = (resume or {}).get('content')
    if isinstance(content, dict):
        identity = str((content.get('personal') or {}).get('identity') or '').strip()
        if any(k in identity for k in ('应届', '在校', '学生')):
            return True, identity
    raw = str((resume or {}).get('text') or '')
    for marker in ('应届毕业生', '在校生', '在读本科', '在读硕士', '应届生'):
        if marker in raw:
            return True, marker
    return False, ''


def _required_experience_years(text: str) -> int | None:
    clean = (text or '').strip()
    if not clean or any(word in clean for word in ('不限', '优先', '应届', '实习', '无经验')):
        return None
    match = re.search(r'(\d+)\s*(?:\+|以上|年及以上|年以上|-\d+年)', clean)
    if match:
        years = int(match.group(1))
        if years >= 3:
            return years
    return None


def hard_conflict_result(resume: dict, job: dict, profile) -> dict | None:
    """在调用 LLM 核验前，用高置信确定性规则拦截明确的学历/经验硬性冲突。
    无明确硬冲突时返回 None，交由 LLM 正常核验。"""
    resume_edu, edu_quote = _resume_highest_education(resume)
    is_student, student_quote = _is_student_or_graduate(resume)
    work_entries = ((resume.get('content') or {}).get('work') or []) if isinstance(resume.get('content'), dict) else []

    conflict_reason = ''
    conflict_req = None

    for req in profile.requirements:
        if not req.hard:
            continue
        source_text = f'{req.label} {req.source}'
        if req.dimension == 'education' and resume_edu is not None:
            needed = _required_education_level(source_text)
            if needed is not None and resume_edu < needed:
                conflict_req = req
                conflict_reason = f'岗位硬性学历要求高于简历当前最高学历（{edu_quote}）。'
                break
        if req.dimension == 'experience' and is_student and len(work_entries) <= 1:
            needed_years = _required_experience_years(source_text)
            if needed_years is not None:
                conflict_req = req
                conflict_reason = f'岗位硬性要求 {needed_years} 年以上工作经验，与当前身份（{student_quote}）存在明显冲突。'
                break

    if conflict_req is None:
        return None

    items = []
    for req in profile.requirements:
        is_hit = req is conflict_req
        items.append({
            'requirement': req.label,
            'category': req.dimension,
            'importance': req.importance,
            'hard': req.hard,
            'objective': req.objective,
            'kind': 'objective' if req.objective else 'ability',
            'score': 0,
            'status': 'conflict' if is_hit else 'missing_evidence',
            'explanation': conflict_reason if is_hit else '因存在硬性条件冲突，已跳过深度语义核验。',
            'job_evidence': req.source,
            'resume_evidence': (edu_quote if req.dimension == 'education' else student_quote) if is_hit else '',
        })
    return {
        'priority_score': 0,
        'base_score': 0,
        'dimensions': {},
        'coverage': 0.0,
        'items': items,
        'achievements': [],
        'bonus': 0,
        'job_type': profile.job_type,
        'conflict': True,
        'scorable': True,
        'prefiltered': True,
    }
