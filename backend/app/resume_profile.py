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
ALL_LABELS = '|'.join(re.escape(label) for labels in LABELS.values() for label in labels)


def parse_profile(text):
    fields, evidence = {}, {}
    # Accept inline labelled fields and values on the next PDF/table line.
    pattern = re.compile(r'(?P<label>' + ALL_LABELS + r')\s*[:：]\s*(?P<value>.*?)(?=(?:' + ALL_LABELS + r')\s*[:：]|[\n；;|]|$)')
    labels_to_keys = {label: key for key, labels in LABELS.items() for label in labels}
    for match in pattern.finditer(text):
        # A requirement pasted into a resume is not the applicant's qualification.
        line_start = text.rfind('\n', 0, match.start()) + 1
        prefix = text[line_start:match.start()]
        headings = list(re.finditer(r'(?:^|\n)\s*(岗位要求|招聘要求|任职要求|求职意向|个人信息|教育背景|教育经历|工作经历|项目经历)\s*[:：]?\s*(?:\n|$)', text[:line_start]))
        in_requirements = bool(headings and headings[-1][1] in ['岗位要求', '招聘要求', '任职要求'])
        if in_requirements or any(word in prefix for word in ['要求', '招聘', '岗位需求']):
            continue
        key = labels_to_keys[match['label']]
        raw = match['value'].strip()
        if not raw or key in fields or raw in ['不限', '面议', '待定', '保密']:
            continue
        value = None
        if key == 'education':
            degree = re.match(r'(博士|硕士|本科|大专|中专|高中)', raw)
            primary = re.split(r'[（(]', raw, maxsplit=1)[0]
            value = degree[1] if degree and not any(word in primary for word in ['在读', '未毕业', '肄业']) else None
        elif key == 'categories':
            value = [code for label, code in [('全职', 'full_time'), ('实习', 'internship')] if label in raw]
        elif key == 'min_salary':
            # Only explicit monthly amounts are used. Annual and negotiable pay stay unset.
            number = re.match(r'(?:人民币\s*)?(\d{1,3}(?:[,，]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*([kKwW千万]?)', raw)
            monthly = '月' in match['label'] or '月' in raw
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
    return {'fields': fields, 'evidence': evidence, 'missing_fields': [key for key in LABELS if key not in fields], 'method': 'explicit-labels-v1'}
