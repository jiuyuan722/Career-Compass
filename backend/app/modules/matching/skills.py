"""Skill synonym normalization, BM25 lexical scoring, text denoising, and deterministic pre-checks."""
import html
import math
import re
from collections import Counter

from app.modules.jobs.filters import EDUCATION

PLACEHOLDER_VALUES = {
    '不限', '无要求', '经验不限', '学历不限', '专业不限', '其他', '无', '暂无',
    '面议', '未知', '不要求', '经验无要求', '学历无要求', '无经验要求', '无学历要求', '无专业要求',
}

_HTML_BREAK_RE = re.compile(r'(?i)<\s*(?:br\s*/?|/\s*(?:p|div|li|tr|h[1-6]))\s*>')
_HTML_TAG_RE = re.compile(r'<[^>]+>')
_CSS_FRAGMENT_RE = re.compile(r'(?i)(?:text-align|text-justify|text-autospace|line-height|font-family|font-size|margin|padding|color|background)\s*:\s*[^;\n"<>]+;?')
_NOISE_BENEFIT_RE = re.compile(r'工资待遇|薪资待遇|薪资福利|购买社保|五险一金|周末双休|带薪年假|包吃住|餐补|房补|工作地点\s*[：:]|上班时间\s*[：:]|联系电话|联系邮箱|投递邮箱|简历投递|应聘方式')
_SOFT_BOILERPLATE_RE = re.compile(r'抗压能力|吃苦耐劳|服从安排|服从管理|责任心强|有责任心|团队合作|团队协作|沟通能力|沟通表达|学习能力强|性格开朗|积极主动|踏实肯干|诚实守信|品行端正|身心健康')
_CONCRETE_SIGNAL_RE = re.compile(r'[A-Za-z]{2,}|开发|设计|算法|测试|运维|数据|财务|会计|法律|销售|运营|产品|分析|项目|实验|研究|临床|教学|翻译|审计|工程|架构|数据库|前端|后端|模型|系统|机械|电气|材料|化工|医药|证券|银行|风控|供应链|采购|人力|行政|法务|税务|专利|媒体|文案|剪辑|视觉|交互|测绘|建筑|土木|水利|农学')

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


def build_bm25_index(docs: list[tuple[str, str]]) -> dict:
    """预分词构建内存 BM25 倒排词频索引，避免每次匹配重复对全库岗位分词。"""
    doc_counters: dict[str, Counter] = {}
    doc_lengths: dict[str, int] = {}
    postings: dict[str, list[tuple[str, int]]] = {}
    for doc_id, text in docs:
        terms = normalized_tokens(text)
        counts = Counter(terms)
        doc_counters[doc_id] = counts
        doc_lengths[doc_id] = len(terms)
        for term, tf in counts.items():
            postings.setdefault(term, []).append((doc_id, tf))
    total_docs = len(docs)
    avgdl = sum(doc_lengths.values()) / max(1, total_docs)
    return {
        'doc_lengths': doc_lengths,
        'postings': postings,
        'total_docs': total_docs,
        'avgdl': avgdl,
    }


def bm25_scores_from_index(
    query_text: str,
    index: dict,
    doc_ids: set[str] | None = None,
    k1: float = 1.5,
    b: float = 0.75,
) -> dict[str, float]:
    """基于预构建倒排索引快速计算 BM25 分数，耗时从秒级降至毫秒级。"""
    if not index or not index.get('total_docs'):
        return {}
    query_terms = set(normalized_tokens(query_text))
    if not query_terms:
        return {}
    total_docs = index['total_docs']
    avgdl = max(1.0, float(index['avgdl']))
    doc_lengths = index['doc_lengths']
    postings = index['postings']
    scores: dict[str, float] = {}
    for term in query_terms:
        plist = postings.get(term)
        if not plist:
            continue
        df = len(plist)
        idf = math.log(1.0 + (total_docs - df + 0.5) / (df + 0.5))
        for doc_id, tf in plist:
            if doc_ids is not None and doc_id not in doc_ids:
                continue
            dl = doc_lengths.get(doc_id, 0)
            denom = tf + k1 * (1.0 - b + b * (dl / avgdl))
            scores[doc_id] = scores.get(doc_id, 0.0) + idf * (tf * (k1 + 1.0)) / denom
    return scores


def bm25_scores(query_text: str, docs: list[tuple[str, str]], k1: float = 1.5, b: float = 0.75) -> dict[str, float]:
    """对候选文档列表计算标准 BM25（含 IDF 加权与技能归一化），返回 {doc_id: score}。"""
    if not docs:
        return {}
    index = build_bm25_index(docs)
    raw = bm25_scores_from_index(query_text, index, k1=k1, b=b)
    return {doc_id: raw.get(doc_id, 0.0) for doc_id, _ in docs}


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


def clean_job_description(description: str) -> str:
    """剥离 JD 中的 HTML 标签、实体与残留 CSS 样式片段，输出干净纯文本。"""
    text = html.unescape(str(description or ''))
    if '<' in text and '>' in text:
        text = _HTML_BREAK_RE.sub('\n', text)
        text = _HTML_TAG_RE.sub('', text)
    text = _CSS_FRAGMENT_RE.sub('', text)
    text = text.replace('\xa0', ' ').replace('\r\n', '\n').replace('\r', '\n')
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.split('\n')]
    return '\n'.join(line for line in lines if line)


def is_noise_clause(line: str) -> bool:
    """识别 HTML/CSS 残片、福利联系噪音和无实质技术信号的纯软性套话。"""
    text = (line or '').strip()
    if not text or text in PLACEHOLDER_VALUES:
        return True
    if '<' in text or '>' in text or 'style=' in text.lower() or _CSS_FRAGMENT_RE.search(text):
        return True
    if _NOISE_BENEFIT_RE.search(text):
        return True
    if len(text) <= 32 and _SOFT_BOILERPLATE_RE.search(text) and not _CONCRETE_SIGNAL_RE.search(text):
        return True
    return False


def job_embedding_text(job: dict) -> str:
    """构造去噪后的岗位核心语义文本（与去噪简历对称），剔除公司简介、福利与 HTML 噪声。"""
    parts: list[str] = []
    title = str((job or {}).get('title') or '').strip()
    if title:
        parts.append(f'岗位：{title}')
    meta = []
    for key, label in (('education', '学历'), ('major', '专业'), ('experience', '经验')):
        val = str((job or {}).get(key) or '').strip()
        if val and val not in PLACEHOLDER_VALUES:
            meta.append(f'{label}：{val}')
    if meta:
        parts.append('；'.join(meta))

    reqs = ((job or {}).get('matching_profile') or {}).get('requirements') or []
    req_lines = []
    seen = set()
    for req in reqs:
        if not isinstance(req, dict):
            continue
        label = str(req.get('label') or '').strip()
        if not label or is_noise_clause(label) or label in seen:
            continue
        seen.add(label)
        req_lines.append(label)
    if req_lines:
        parts.append('核心要求：' + '；'.join(req_lines))
    else:
        desc = clean_job_description(str((job or {}).get('description') or ''))
        if desc:
            parts.append(desc[:1500])
    return '\n'.join(parts).strip()[:1800]


def evaluate_objective_requirement(resume: dict, req) -> dict | None:
    """对高置信度的学历/经验客观门槛直接规则判定，避免大模型漂移并减少核验条目。"""
    if not getattr(req, 'objective', False):
        return None
    source_text = f'{req.label} {req.source}'
    if req.dimension == 'education':
        needed = _required_education_level(source_text)
        if needed is None:
            return None
        # 若包含专业要求（如“计算机相关专业本科”），交给大模型结合专业一起判断
        if '专业' in source_text and not any(k in source_text for k in ('专业不限', '不限专业')):
            return None
        resume_edu, edu_quote = _resume_highest_education(resume)
        if resume_edu is None or not edu_quote or edu_quote not in str(resume.get('text') or ''):
            return None
        if resume_edu >= needed:
            return {
                'score': 100,
                'status': 'matched',
                'evidence': edu_quote,
                'explanation': f'简历最高学历（{edu_quote}）满足岗位学历门槛。',
            }
        return {
            'score': 0,
            'status': 'conflict',
            'evidence': edu_quote,
            'explanation': f'简历最高学历（{edu_quote}）低于岗位学历要求。',
        }
    if req.dimension == 'experience':
        is_student, student_quote = _is_student_or_graduate(resume)
        work_entries = ((resume.get('content') or {}).get('work') or []) if isinstance(resume.get('content'), dict) else []
        if is_student and student_quote and student_quote in str(resume.get('text') or ''):
            if any(k in source_text for k in ('应届', '在校', '实习')):
                return {
                    'score': 100,
                    'status': 'matched',
                    'evidence': student_quote,
                    'explanation': f'简历身份（{student_quote}）符合岗位应届/实习要求。',
                }
            needed_years = _required_experience_years(source_text)
            if needed_years is not None and len(work_entries) <= 1:
                return {
                    'score': 0,
                    'status': 'conflict',
                    'evidence': student_quote,
                    'explanation': f'岗位要求 {needed_years} 年以上工作经验，与当前身份（{student_quote}）冲突。',
                }
    return None


def extract_resume_hard_profile(resume: dict) -> dict:
    """在简历保存时预提取确定性硬指标画像（最高学历、应届/在校身份、工作经历条数），供匹配前直筛。"""
    existing = (resume or {}).get('hard_profile')
    if isinstance(existing, dict) and 'education_level' in existing and 'is_student' in existing:
        return existing
    edu_level, edu_quote = _resume_highest_education(resume or {})
    is_student, student_quote = _is_student_or_graduate(resume or {})
    content = (resume or {}).get('content')
    work_entries = (content.get('work') or []) if isinstance(content, dict) else []
    return {
        'education_level': edu_level,
        'education_label': edu_quote,
        'is_student': is_student,
        'student_label': student_quote,
        'work_count': len(work_entries),
    }


def extract_job_hard_thresholds(job: dict) -> dict:
    """提取岗位确定性硬门槛（明确学历下限与明确多年经验下限，排除‘优先’类软要求）。"""
    edu_level = None
    exp_years = None
    edu_field = str((job or {}).get('education') or '').strip()
    if edu_field and edu_field not in PLACEHOLDER_VALUES:
        edu_level = _required_education_level(edu_field)
    exp_field = str((job or {}).get('experience') or '').strip()
    if exp_field and exp_field not in PLACEHOLDER_VALUES:
        exp_years = _required_experience_years(exp_field)

    reqs = ((job or {}).get('matching_profile') or {}).get('requirements') or []
    for req in reqs:
        if not isinstance(req, dict) or not req.get('hard'):
            continue
        source_text = f"{req.get('label', '')} {req.get('source', '')}"
        if req.get('dimension') == 'education':
            lvl = _required_education_level(source_text)
            if lvl is not None and (edu_level is None or lvl > edu_level):
                edu_level = lvl
        elif req.get('dimension') == 'experience':
            yrs = _required_experience_years(source_text)
            if yrs is not None and (exp_years is None or yrs > exp_years):
                exp_years = yrs
    return {'education_level': edu_level, 'experience_years': exp_years}


def passes_hard_thresholds(resume_hard: dict, job_hard: dict) -> bool:
    """高置信度硬门槛直筛：仅拦截明确的学历不达标与应届生-高年限社招冲突，不做软分类误杀。"""
    if not resume_hard or not job_hard:
        return True
    r_edu = resume_hard.get('education_level')
    j_edu = job_hard.get('education_level')
    if r_edu is not None and j_edu is not None and r_edu < j_edu:
        return False
    j_exp = job_hard.get('experience_years')
    if j_exp is not None and resume_hard.get('is_student') and int(resume_hard.get('work_count') or 0) <= 1:
        return False
    return True
