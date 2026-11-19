"""Conservative label extraction; evidence always refers to supplied text."""
import re

LABELS = {
    '姓名': r'(?:姓名|持证人|学生姓名|获奖人)',
    '单位或机构': r'(?:单位名称|用人单位|实习单位|颁发机构|发证机构|主办单位|授予单位|学校名称)',
    '毕业院校': r'(?:毕业院校|毕业学校|院校名称)',
    '学历层次': r'(?:学历层次|学历)',
    '专业': r'(?:专业|所学专业)',
    '材料名称': r'(?:证书名称|材料名称|协议名称|奖项名称|赛事名称|培训名称)',
    '日期': r'(?:签订日期|发证日期|颁发日期|获奖日期|取得日期|出具日期|毕业日期|有效期|日期)',
    '编号': r'(?:证书编号|毕业证书编号|协议编号|证件编号|编号)',
    '岗位': r'(?:实习岗位|岗位|职位)',
    '实习时间': r'(?:实习时间|实习起止时间|实习期限)',
    '开始日期': r'(?:开始日期|实习开始日期)',
    '结束日期': r'(?:结束日期|实习结束日期)',
    '奖项等级': r'(?:获奖等级|奖项等级)',
}

def fields(text):
    result = []
    for line in text.splitlines():
        for label, pattern in LABELS.items():
            match = re.fullmatch(r'\s*' + pattern + r'\s*[:：]\s*(.{1,300}?)\s*', line)
            if match:
                result.append({'label': label, 'value': match.group(1), 'source': line})
    return result[:100]


def checks(text, category):
    """Field completeness only; no authenticity inference from OCR or user edits."""
    found = {field['label'] for field in fields(text)}
    requirements = {
        'education': [('姓名',), ('毕业院校', '单位或机构'), ('学历层次',), ('专业',)],
        'certificate': [('姓名',), ('材料名称',), ('单位或机构',)],
        'internship': [('姓名',), ('单位或机构',), ('岗位',), ('实习时间', '开始日期')],
    }.get(category, [('姓名',)])
    result = []
    for alternatives in requirements:
        present = bool(found.intersection(alternatives))
        result.append({'label': alternatives[0], 'status': 'recognized' if present else 'needs_confirmation',
                       'message': '已识别，需对照原件核对' if present else '未识别到明确标注，请对照原件确认'})
    if category == 'internship' and '开始日期' in found and '实习时间' not in found:
        result.append({'label': '结束日期', 'status': 'recognized' if '结束日期' in found else 'needs_confirmation',
                       'message': '已识别，需对照原件核对' if '结束日期' in found else '未识别到结束日期，请对照原件确认'})
    return result
