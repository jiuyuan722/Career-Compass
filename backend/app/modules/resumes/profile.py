"""Evidence-based extraction of explicit resume facts and job preferences."""
import re

LABELS = {
    'positions': ['期望岗位', '期望职位', '求职岗位', '求职职位', '求职意向', '意向岗位'],
    'locations': ['意向城市', '期望城市', '求职城市', '期望工作地点', '意向工作地点'],
    'categories': ['工作性质', '求职类型', '求职性质'],
    'education': ['最高学历', '本人学历', '学历'],
    'min_salary': ['最低月薪', '期望月薪', '期望薪资', '期望薪酬'],
    'industries': ['意向行业', '期望行业', '行业类别'],
    'majors': ['所学专业', '专业名称', '专业'],
}
SPACED_LABELS = '|'.join(r'[ \t\u3000]*'.join(map(re.escape, label)) for labels in LABELS.values() for label in sorted(labels, key=len, reverse=True))
HEADINGS = '岗位要求|招聘要求|任职要求|求职意向|基本信息|个人信息|教育背景|教育经历|工作经历|实习经历|项目经历|专业技能|技能特长|技能证书|校园经历|获奖情况|自我评价'
# Only exact standalone academic names within education sections are accepted.
# Other majors still work through explicit labels; do not turn arbitrary prose into a major.
COMMON_MAJORS = set('计算机科学与技术 软件工程 网络工程 信息安全 物联网工程 数据科学与大数据技术 人工智能 智能科学与技术 电子信息工程 通信工程 自动化 电气工程及其自动化 机械设计制造及其自动化 土木工程 工程管理 工商管理 会计学 财务管理 市场营销 人力资源管理 电子商务 金融学 经济学 国际经济与贸易 法学 汉语言文学 英语 数学与应用数学 统计学 应用统计学 教育学 学前教育 小学教育 临床医学 护理学 药学 生物科学 化学 物理学'.split())


def section_before(text, offset):
    headings = list(re.finditer(r'(?:^|\n)\s*(' + HEADINGS + r')\s*[:：]?\s*(?:\n|$)', text[:offset]))
    return headings[-1][1] if headings else ''


def parse_profile(text):
    fields, evidence = {}, {}
    # Accept inline labelled fields and values on the next PDF/table line.
    pattern = re.compile(r'(?P<label>' + SPACED_LABELS + r')\s*[:：]\s*(?P<value>.*?)(?=(?:' + SPACED_LABELS + r')\s*[:：]|[\n；;|]|$)')
    table_pattern = re.compile(r'(?m)^[ \t]*(?P<label>' + SPACED_LABELS + r')(?:[ \t]+|[ \t]*\n[ \t]*)(?P<value>(?!(?:' + SPACED_LABELS + r')(?:\s*[:：]|\s|$))[^\n；;|]+)')
    labels_to_keys = {label: key for key, labels in LABELS.items() for label in labels}
    matches = sorted([*pattern.finditer(text), *table_pattern.finditer(text)], key=lambda match: match.start())
    for match in matches:
        # A requirement pasted into a resume is not the applicant's qualification.
        line_start = text.rfind('\n', 0, match.start()) + 1
        prefix = text[line_start:match.start()]
        in_requirements = section_before(text, line_start) in ['岗位要求', '招聘要求', '任职要求']
        if in_requirements or any(word in prefix for word in ['要求', '招聘', '岗位需求']):
            continue
        label = re.sub(r'\s+', '', match['label'])
        key = labels_to_keys[label]
        raw = match['value'].strip()
        if not raw or key in fields or raw in ['不限', '面议', '待定', '保密']:
            continue
        if re.match(r'^(?:' + SPACED_LABELS + r')(?:\s*[:：]|\s|$)', raw):
            continue
        value = None
        if key == 'education':
            degree = re.match(r'(博士|硕士|本科|大专|中专|高中)', raw)
            primary, _, annotation = raw.replace('（', '(').partition('(')
            annotation_degrees = set(re.findall(r'博士|硕士|本科|大专|中专|高中', annotation))
            # “本科（在读硕士）” still declares an attained bachelor degree.
            status_context = primary if degree and annotation_degrees and degree[1] not in annotation_degrees else raw
            value = degree[1] if degree and not any(word in status_context for word in ['在读', '未毕业', '肄业', '攻读', '在校', '预计', '应届']) else None
        elif key == 'categories':
            value = [code for label, code in [('全职', 'full_time'), ('实习', 'internship')] if label in raw]
        elif key == 'min_salary':
            # Only explicit monthly amounts are used. Annual and negotiable pay stay unset.
            number = re.match(r'(?:人民币\s*)?(\d{1,3}(?:[,，]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*([kKwW千万]?)', raw)
            monthly = '月' in label or '月' in raw
            if number and monthly and not any(unit in raw for unit in ['年', '天', '日', '小时', '时薪', '面议', '每周', '/周']):
                scale = {'k': 1000, 'w': 10000, '千': 1000, '万': 10000}.get(number[2].lower(), 1)
                amount = int(float(number[1].replace(',', '').replace('，', '')) * scale)
                if 0 < amount <= 100000:
                    value = amount
        else:
            value = [part.strip() for part in re.split(r'[,，、/]+', raw) if part.strip()][:20]
        if value:
            fields[key] = value
            evidence[key] = match[0].strip()
    for match in re.finditer(r'(?m)^[ \t]*(?P<value>[^\n]+)', text):
        if section_before(text, match.start()) not in {'教育背景', '教育经历'}:
            continue
        raw = match['value'].strip()
        if 'majors' not in fields and raw in COMMON_MAJORS:
            fields['majors'] = [raw]
            evidence['majors'] = match[0].strip()
        if 'education' not in fields and raw in {'博士', '硕士', '本科', '大专', '中专', '高中'}:
            fields['education'] = raw
            evidence['education'] = match[0].strip()
    return {'fields': fields, 'evidence': evidence, 'missing_fields': [key for key in LABELS if key not in fields], 'method': 'explicit-labels-and-education-v2'}
