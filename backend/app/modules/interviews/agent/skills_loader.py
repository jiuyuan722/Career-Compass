"""按岗位族动态加载面试 Skill（内存缓存 + 分角色按节裁剪注入，耗时 <0.1ms）。"""
from functools import lru_cache
from pathlib import Path
import re

SKILLS_DIR = Path(__file__).resolve().parent / 'skills'

SECTION_HEADERS = {
    'interviewer': '提问与深挖策略',
    'evaluator': '判分口径与红线',
    'coach': '复盘补强方向',
}

# 按郑大就业库真实行业/职能分布映射 7 大岗位族 + 通用兜底
_SKILL_RULES: list[tuple[str, tuple[str, ...]]] = [
    ('data_ai', ('算法', '机器学习', '深度学习', '大模型', 'llm', 'nlp', 'cv', '数据科学', '数据分析', '数据挖掘', '数仓', 'bi', '科研', '研究员', '量化', 'ai应用')),
    ('software', ('后端', '前端', '全栈', 'java', 'python', 'golang', 'c++', '软件', '开发工程师', '程序员', '测试开发', '测试工程师', '运维', 'devops', 'sre', '嵌入式', '移动端', 'android', 'ios', '网络安全', '信息传输')),
    ('medical', ('医生', '医师', '临床', '护理', '护士', '药学', '药师', '医药', '检验', '医学', '医疗', '医院', '卫生和社会工作', '口腔', '康复', '公卫', '生物医药')),
    ('education', ('教师', '老师', '讲师', '教研', '助教', '辅导员', '班主任', '教育', '教学', '学科', '中小学', '高校')),
    ('engineering', ('机械', '电气', '自动化', '化工', '化学', '材料', '土木', '建筑', '水利', '暖通', '结构', '工艺', '质量工程师', '制造', '硬件', '电子工程师', '测绘', '能源', '电力', '环保', '地质', '采矿', '冶金', '机电', '模具')),
    ('finance_hr', ('财务', '会计', '审计', '税务', '出纳', '金融', '银行', '证券', '风控', '法务', '律师', '合规', '人力', 'hr', '招聘', '薪酬', '行政', '文员', '董秘', '内控')),
    ('business_ops', ('产品经理', '产品运营', '运营', '市场', '营销', '销售', '管培', '管理培训生', '客户经理', '商务', '供应链', '采购', '物流', '电商', '品牌', '新媒体', '策划', '咨询', '零售')),
]


def _parse_skill_markdown(path: Path) -> dict:
    raw = path.read_text(encoding='utf-8').strip()
    meta: dict[str, str] = {'id': path.stem, 'name': path.stem}
    body = raw
    if raw.startswith('---'):
        parts = raw.split('---', 2)
        if len(parts) == 3:
            for line in parts[1].splitlines():
                if ':' in line:
                    k, v = line.split(':', 1)
                    meta[k.strip()] = v.strip().strip('"').strip("'")
            body = parts[2].strip()

    sections: dict[str, str] = {}
    current_key = None
    buf: list[str] = []
    header_to_key = {v: k for k, v in SECTION_HEADERS.items()}

    def _flush():
        if current_key is not None:
            sections[current_key] = '\n'.join(buf).strip()

    for line in body.splitlines():
        m = re.match(r'^##\s+(.+?)\s*$', line)
        if m:
            _flush()
            current_key = header_to_key.get(m.group(1).strip())
            buf = []
        elif current_key is not None:
            buf.append(line)
    _flush()
    return {
        'id': meta.get('id') or path.stem,
        'name': meta.get('name') or path.stem,
        'sections': sections,
    }


@lru_cache(maxsize=1)
def load_all_skills() -> dict[str, dict]:
    """启动时一次性将全部面试 Skill Markdown 读入内存字典。"""
    skills: dict[str, dict] = {}
    if SKILLS_DIR.exists():
        for path in sorted(SKILLS_DIR.glob('*.md')):
            parsed = _parse_skill_markdown(path)
            skills[parsed['id']] = parsed
    return skills


def resolve_skill_id(job: dict | None, job_family: str | None = None) -> str:
    """毫秒级将目标岗位映射到 8 大面试 Skill 之一，兜底返回 general。"""
    family = str(job_family or '').strip().casefold()
    if family in {'backend', 'frontend', 'qa', 'software'}:
        return 'software'
    if family in {'data', 'ai', 'algorithm', 'data_ai'}:
        return 'data_ai'
    if family in {'product', 'operations', 'sales', 'business_ops'}:
        return 'business_ops'
    if family in {'engineering', 'medical', 'education', 'finance_hr'}:
        return family

    job = job or {}
    # 优先看标题与职能，其次看行业与描述前 400 字
    primary = ' '.join(str(job.get(k) or '') for k in ('title', 'job_function')).casefold()
    secondary = ' '.join([
        str(job.get('industry') or ''),
        str(job.get('major') or ''),
        str(job.get('description') or '')[:400],
    ]).casefold()

    for skill_id, keywords in _SKILL_RULES:
        if any(kw in primary for kw in keywords):
            return skill_id
    for skill_id, keywords in _SKILL_RULES:
        if any(kw in secondary for kw in keywords):
            return skill_id
    return 'general'


def get_skill_meta(skill_id: str) -> dict:
    skills = load_all_skills()
    return skills.get(skill_id) or skills.get('general') or {'id': 'general', 'name': '通用综合面试', 'sections': {}}


def get_skill_section(skill_id: str, role: str) -> str:
    """按角色裁剪返回单节指导文案（interviewer / evaluator / coach），控制 Token 零膨胀。"""
    meta = get_skill_meta(skill_id)
    text = (meta.get('sections') or {}).get(role, '').strip()
    if text:
        return text
    fallback = get_skill_meta('general')
    return (fallback.get('sections') or {}).get(role, '').strip()
